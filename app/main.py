import asyncio
import json
import logging
import re
import secrets
import time
from contextlib import asynccontextmanager
from pathlib import Path
from urllib.parse import quote

import pymysql
from fastapi import Depends, FastAPI, HTTPException, Request, Response
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

from . import config, db, provision, security
from .broker import Broker, BrokerError

log = logging.getLogger('uvicorn.error')
STATIC = Path(__file__).parent / 'static'
COOKIE = 'map_session'
NAME = r'^[A-Za-z0-9_-]{1,32}$'
TOKEN_SECONDS = 15 * 60
listeners = {}  # asyncio.Queue -> the user watching it
loop = None

LATEST = """SELECT `timestamp` AS time, lat, lon, acc, batt, vel, alt, cog
            FROM locations WHERE `user` = %s AND `device` = %s AND `timestamp` >= %s
            ORDER BY `timestamp` DESC, id DESC LIMIT 1"""


def number(value):
    return value if isinstance(value, (int, float)) and not isinstance(value, bool) else None


def record(ot_user, device_name, data):
    """Store a location from a registered device and push it to open maps."""
    device = db.one('SELECT * FROM devices WHERE ot_user = %s AND device = %s',
                    (ot_user, device_name))
    lat, lon, tst = number(data.get('lat')), number(data.get('lon')), number(data.get('tst'))
    if not device or lat is None or lon is None or tst is None:
        return
    if not (-90 <= lat <= 90 and -180 <= lon <= 180):
        return
    row = {'user': ot_user, 'device': device_name, 'timestamp': int(tst), 'lat': lat, 'lon': lon}
    for key in ('acc', 'batt', 'vel', 'alt', 'cog', 'vac', 'bs', 'p'):
        row[key] = number(data.get(key))
    for key, source in (('conn', 'conn'), ('tid', 'tid'), ('trigger', 't'),
                        ('ssid', 'SSID'), ('event', 'event')):
        value = data.get(source)
        row[key] = str(value)[:255] if value is not None else None
    row['inregions'] = json.dumps(data.get('inregions', []))
    columns = ', '.join(f'`{key}`' for key in row)
    marks = ', '.join(['%s'] * len(row))
    db.execute(f'INSERT INTO locations ({columns}) VALUES ({marks})', list(row.values()))
    point = db.one(LATEST, (ot_user, device_name, device['history_from']))
    if point:
        event = {'device_id': device['id'], **point}
        loop.call_soon_threadsafe(publish, device['account_id'], event)


def publish(account_id, event):
    for waiting, user in list(listeners.items()):
        if user['role'] == 'global' or user['account_id'] == account_id:
            if not waiting.full():
                waiting.put_nowait(event)


broker = Broker(record)


@asynccontextmanager
async def lifespan(app):
    global loop
    loop = asyncio.get_running_loop()
    await asyncio.to_thread(db.init)
    broker.start()
    yield
    broker.stop()


app = FastAPI(lifespan=lifespan, docs_url=None, redoc_url=None, openapi_url=None)


@app.middleware('http')
async def headers(request, call_next):
    # A JSON content type can't be sent cross-site without CORS approval (CSRF)
    if request.method in ('POST', 'PATCH', 'DELETE') and \
            request.headers.get('content-type', '').split(';')[0] != 'application/json':
        return JSONResponse({'detail': 'Send application/json.'}, status_code=415)
    response = await call_next(request)
    response.headers['X-Frame-Options'] = 'DENY'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Referrer-Policy'] = 'no-referrer'
    if request.url.path.startswith(('/api/', '/p/')):
        response.headers['Cache-Control'] = 'no-store'
    elif request.url.path == '/' or request.url.path.startswith('/static/'):
        # Ask each time, so an update is picked up (unchanged files answer 304)
        response.headers['Cache-Control'] = 'no-cache'
    return response


@app.exception_handler(BrokerError)
async def broker_failed(request, error):
    return JSONResponse({'detail': str(error)}, status_code=502)


@app.exception_handler(pymysql.err.IntegrityError)
async def duplicate(request, error):
    return JSONResponse({'detail': 'That name is already in use.'}, status_code=409)


# Sessions ----------------------------------------------------------------

def client_address(request):
    return request.client.host if request.client else ''


def session_user(request):
    token = request.cookies.get(COOKIE)
    if not token:
        return None
    return db.one("""SELECT u.id, u.username, u.role, u.account_id, a.name AS account
                     FROM sessions s JOIN users u ON u.id = s.user_id
                     JOIN accounts a ON a.id = u.account_id
                     WHERE s.token_hash = %s AND s.expires_at > %s""",
                  (security.token_hash(token), int(time.time())))


def signed_in(request: Request):
    user = session_user(request)
    if not user:
        raise HTTPException(401, 'Sign in first.')
    return user


def admin(user=Depends(signed_in)):
    if user['role'] == 'member':
        raise HTTPException(403, 'Admins only.')
    return user


def global_admin(user=Depends(signed_in)):
    if user['role'] != 'global':
        raise HTTPException(403, 'Global admins only.')
    return user


def start_session(request, response, user_id):
    token = secrets.token_hex(32)
    db.execute('DELETE FROM sessions WHERE expires_at < %s', (int(time.time()),))
    db.execute('INSERT INTO sessions VALUES (%s, %s, %s)',
               (security.token_hash(token), user_id, int(time.time()) + security.SESSION_SECONDS))
    response.set_cookie(COOKIE, token, max_age=security.SESSION_SECONDS, httponly=True,
                        samesite='lax', secure=request.url.scheme == 'https')


def needs_setup():
    return not db.one("SELECT 1 FROM settings WHERE name = 'setup'")


def check_new_password(password):
    if len(password) < security.MIN_PASSWORD:
        raise HTTPException(422, f'Password: at least {security.MIN_PASSWORD} characters.')


class Credentials(BaseModel):
    username: str = Field(pattern=NAME)
    password: str = Field(max_length=200)


class Setup(Credentials):
    account: str = Field(min_length=1, max_length=100)
    token: str = ''


@app.get('/api/state')
def state(request: Request):
    return {'setup': needs_setup(), 'setup_token_required': bool(config.SETUP_TOKEN),
            'user': session_user(request), 'style': config.MAP_STYLE_URL,
            'dark_style': config.MAP_STYLE_DARK_URL,
            'satellite': {'url': config.MAP_SATELLITE_URL,
                          'attribution': config.MAP_SATELLITE_ATTRIBUTION,
                          'max_zoom': config.MAP_SATELLITE_MAX_ZOOM}}


@app.post('/api/setup')
def setup(body: Setup, request: Request, response: Response):
    if config.SETUP_TOKEN and not secrets.compare_digest(
            body.token.encode(), config.SETUP_TOKEN.encode()):
        raise HTTPException(403, 'Wrong setup token.')
    check_new_password(body.password)
    password_hash = security.hash_password(body.password)
    with db.cursor() as cur:
        # The primary key lets exactly one request win, however many arrive
        try:
            cur.execute("INSERT INTO settings VALUES ('setup', 'done')")
        except pymysql.err.IntegrityError:
            raise HTTPException(409, 'Setup has already been done.')
        cur.execute('INSERT INTO accounts (name) VALUES (%s)', (body.account,))
        cur.execute("""INSERT INTO users (account_id, username, password_hash, role)
                       VALUES (%s, %s, %s, 'global')""",
                    (cur.lastrowid, body.username, password_hash))
        user_id = cur.lastrowid
    start_session(request, response, user_id)
    return {}


@app.post('/api/login')
def login(body: Credentials, request: Request, response: Response):
    address = client_address(request)
    if security.throttled(address):
        raise HTTPException(429, 'Too many failed attempts. Try again in 15 minutes.')
    user = db.one('SELECT id, password_hash FROM users WHERE username = %s', (body.username,))
    stored = user['password_hash'] if user else security.DUMMY_HASH
    if not security.check_password(body.password, stored) or not user:
        security.record_failure(address)
        raise HTTPException(401, 'Wrong username or password.')
    start_session(request, response, user['id'])
    return {}


@app.post('/api/logout')
def logout(request: Request, response: Response):
    db.execute('DELETE FROM sessions WHERE token_hash = %s',
               (security.token_hash(request.cookies.get(COOKIE, '')),))
    response.delete_cookie(COOKIE)
    return {}


class PasswordChange(BaseModel):
    current: str = Field(max_length=200)
    password: str = Field(max_length=200)


@app.post('/api/password')
def change_password(body: PasswordChange, request: Request, response: Response,
                    user=Depends(signed_in)):
    stored = db.one('SELECT password_hash FROM users WHERE id = %s', (user['id'],))
    if not security.check_password(body.current, stored['password_hash']):
        raise HTTPException(403, 'Current password is wrong.')
    check_new_password(body.password)
    db.execute('UPDATE users SET password_hash = %s WHERE id = %s',
               (security.hash_password(body.password), user['id']))
    db.execute('DELETE FROM sessions WHERE user_id = %s', (user['id'],))
    start_session(request, response, user['id'])
    return {}


# Accounts and users ------------------------------------------------------

def check_account(user, account_id):
    """Only global admins may act outside their own account."""
    if user['role'] != 'global' and user['account_id'] != account_id:
        raise HTTPException(404, 'Not found.')


class Account(BaseModel):
    name: str = Field(min_length=1, max_length=100)


@app.get('/api/accounts')
def accounts(user=Depends(signed_in)):
    if user['role'] == 'global':
        return db.query('SELECT id, name FROM accounts ORDER BY name')
    return [{'id': user['account_id'], 'name': user['account']}]


@app.post('/api/accounts')
def add_account(body: Account, user=Depends(global_admin)):
    return {'id': db.execute('INSERT INTO accounts (name) VALUES (%s)', (body.name,))}


@app.patch('/api/accounts/{account_id}')
def rename_account(account_id: int, body: Account, user=Depends(admin)):
    check_account(user, account_id)
    db.execute('UPDATE accounts SET name = %s WHERE id = %s', (body.name, account_id))
    return {}


@app.delete('/api/accounts/{account_id}')
def delete_account(account_id: int, user=Depends(global_admin)):
    if account_id == user['account_id']:
        raise HTTPException(409, "You can't delete your own account.")
    for device in db.query('SELECT * FROM devices WHERE account_id = %s', (account_id,)):
        remove_device(device)
    db.execute('DELETE FROM accounts WHERE id = %s', (account_id,))
    return {}


class NewUser(Credentials):
    account_id: int
    role: str = Field(pattern=r'^(member|admin|global)$')


@app.get('/api/users')
def users(user=Depends(admin)):
    sql = 'SELECT id, account_id, username, role FROM users'
    if user['role'] == 'global':
        return db.query(sql + ' ORDER BY username')
    return db.query(sql + ' WHERE account_id = %s ORDER BY username', (user['account_id'],))


@app.post('/api/users')
def add_user(body: NewUser, user=Depends(admin)):
    check_account(user, body.account_id)
    if body.role == 'global' and user['role'] != 'global':
        raise HTTPException(403, 'Only a global admin can create another.')
    check_new_password(body.password)
    db.execute('INSERT INTO users (account_id, username, password_hash, role) VALUES (%s,%s,%s,%s)',
               (body.account_id, body.username, security.hash_password(body.password), body.role))
    return {}


def other_user(user_id, me):
    target = db.one('SELECT * FROM users WHERE id = %s', (user_id,))
    if not target:
        raise HTTPException(404, 'Not found.')
    check_account(me, target['account_id'])
    if target['id'] == me['id']:
        raise HTTPException(409, 'Use "Change password" for your own login.')
    if target['role'] == 'global' and me['role'] != 'global':
        raise HTTPException(403, 'Global admins only.')
    return target


class Reset(BaseModel):
    password: str = Field(max_length=200)


@app.patch('/api/users/{user_id}')
def reset_password(user_id: int, body: Reset, user=Depends(admin)):
    other_user(user_id, user)
    check_new_password(body.password)
    db.execute('UPDATE users SET password_hash = %s WHERE id = %s',
               (security.hash_password(body.password), user_id))
    db.execute('DELETE FROM sessions WHERE user_id = %s', (user_id,))
    return {}


@app.delete('/api/users/{user_id}')
def delete_user(user_id: int, user=Depends(admin)):
    other_user(user_id, user)
    db.execute('DELETE FROM users WHERE id = %s', (user_id,))
    return {}


# Devices -----------------------------------------------------------------

class DeviceEdit(BaseModel):
    label: str = Field(min_length=1, max_length=100)
    tid: str = Field(pattern=r'^[A-Za-z0-9]{1,2}$')
    color: str = Field(pattern=r'^#[0-9a-fA-F]{6}$')


class NewDevice(DeviceEdit):
    account_id: int
    ot_user: str = Field(pattern=NAME)
    device: str = Field(pattern=NAME)


def own_device(device_id, user):
    device = db.one('SELECT * FROM devices WHERE id = %s', (device_id,))
    if not device:
        raise HTTPException(404, 'Not found.')
    check_account(user, device['account_id'])
    return device


def remove_device(device):
    broker.remove_login(device['id'])
    db.execute('DELETE FROM locations WHERE `user` = %s AND `device` = %s',
               (device['ot_user'], device['device']))
    db.execute('DELETE FROM devices WHERE id = %s', (device['id'],))


@app.get('/api/devices')
def devices(user=Depends(signed_in)):
    sql = 'SELECT * FROM devices'
    if user['role'] == 'global':
        rows = db.query(sql + ' ORDER BY label')
    else:
        rows = db.query(sql + ' WHERE account_id = %s ORDER BY label', (user['account_id'],))
    for row in rows:
        row['last'] = db.one(LATEST, (row['ot_user'], row['device'], row['history_from']))
    return rows


@app.post('/api/devices')
def add_device(body: NewDevice, user=Depends(admin)):
    check_account(user, body.account_id)
    if not db.one('SELECT 1 FROM accounts WHERE id = %s', (body.account_id,)):
        raise HTTPException(404, 'No such account.')
    # Only a global admin may adopt history recorded before the device was added
    history_from = 0 if user['role'] == 'global' else int(time.time()) - 60
    device_id = db.execute(
        """INSERT INTO devices (account_id, ot_user, device, label, tid, color, history_from)
           VALUES (%s,%s,%s,%s,%s,%s,%s)""",
        (body.account_id, body.ot_user, body.device, body.label, body.tid, body.color,
         history_from))
    try:
        broker.sync_account(body.account_id)
    except BrokerError as error:
        log.warning('Device added, broker not updated: %s', error)
    return {'id': device_id}


@app.patch('/api/devices/{device_id}')
def edit_device(device_id: int, body: DeviceEdit, user=Depends(admin)):
    own_device(device_id, user)
    db.execute('UPDATE devices SET label = %s, tid = %s, color = %s WHERE id = %s',
               (body.label, body.tid, body.color, device_id))
    return {}


@app.delete('/api/devices/{device_id}')
def delete_device(device_id: int, user=Depends(admin)):
    device = own_device(device_id, user)
    remove_device(device)
    broker.sync_account(device['account_id'])
    return {}


@app.post('/api/devices/{device_id}/locate')
def locate(device_id: int, user=Depends(signed_in)):
    broker.request_location(own_device(device_id, user))
    return {}


@app.get('/api/devices/{device_id}/track')
def track(device_id: int, hours: int = 24, user=Depends(signed_in)):
    device = own_device(device_id, user)
    since = max(device['history_from'], int(time.time()) - max(1, min(hours, 24 * 31)) * 3600)
    # Repeats of the same position (a parked device) are left out before the limit,
    # so the points that are returned all show movement
    rows = db.query("""
        SELECT lon, lat FROM (
            SELECT lon, lat, `timestamp`, id,
                   LAG(lon) OVER w AS previous_lon, LAG(lat) OVER w AS previous_lat
            FROM locations WHERE `user` = %s AND `device` = %s AND `timestamp` >= %s
            WINDOW w AS (ORDER BY `timestamp`, id)
        ) points
        WHERE previous_lon IS NULL OR lon <> previous_lon OR lat <> previous_lat
        ORDER BY `timestamp` DESC, id DESC LIMIT 5000""",
                    (device['ot_user'], device['device'], since))
    return [[row['lon'], row['lat']] for row in reversed(rows)]


# Provisioning ------------------------------------------------------------

def public_url(request):
    return config.PUBLIC_URL or str(request.base_url).rstrip('/')


def issue(device, request):
    """Give the device a new broker password and return its configuration."""
    broker.sync_account(device['account_id'])
    password = provision.new_password()
    broker.set_login(device['id'], password)
    return provision.otrc(device, password, request.url.hostname)


@app.post('/api/devices/{device_id}/provision')
def provision_link(device_id: int, request: Request, user=Depends(admin)):
    """A one-time link. The password is only created when the phone opens it."""
    own_device(device_id, user)
    token = secrets.token_urlsafe(24)
    db.execute('DELETE FROM provision_tokens WHERE device_id = %s OR expires_at < %s',
               (device_id, int(time.time())))
    db.execute('INSERT INTO provision_tokens VALUES (%s, %s, %s)',
               (security.token_hash(token), device_id, int(time.time()) + TOKEN_SECONDS))
    url = f'{public_url(request)}/p/{token}'
    link = 'owntracks:///config?url=' + quote(url, safe='')
    return {'link': link, 'url': url, 'qr': provision.qr_svg(link), 'minutes': TOKEN_SECONDS // 60}


@app.post('/api/devices/{device_id}/otrc')
def provision_file(device_id: int, request: Request, user=Depends(admin)):
    configuration = issue(own_device(device_id, user), request)
    return {'configuration': configuration, 'link': provision.inline_link(configuration)}


@app.get('/p/{token}')
def redeem(token: str, request: Request):
    hashed = security.token_hash(token)
    with db.cursor() as cur:
        cur.execute("""SELECT d.* FROM provision_tokens t JOIN devices d ON d.id = t.device_id
                       WHERE t.token_hash = %s AND t.expires_at > %s FOR UPDATE""",
                    (hashed, int(time.time())))
        device = cur.fetchone()
        if not device:
            raise HTTPException(404, 'This link has been used or has expired.')
        cur.execute('DELETE FROM provision_tokens WHERE token_hash = %s', (hashed,))
        # A broker failure raises here, which leaves the link usable
        return issue(device, request)


# Live updates and pages ---------------------------------------------------

@app.get('/api/events')
async def events(request: Request):
    user = await asyncio.to_thread(signed_in, request)
    waiting = asyncio.Queue(maxsize=100)
    listeners[waiting] = user

    async def stream():
        try:
            yield 'retry: 3000\n\n'
            checked = time.time()
            while True:
                # Stop streaming soon after a logout, deletion or password reset
                if time.time() - checked > 30:
                    if not await asyncio.to_thread(session_user, request):
                        return
                    checked = time.time()
                try:
                    event = await asyncio.wait_for(waiting.get(), 15)
                    yield f'data: {json.dumps(event)}\n\n'
                except asyncio.TimeoutError:
                    yield ': keepalive\n\n'
        finally:
            listeners.pop(waiting, None)

    return StreamingResponse(stream(), media_type='text/event-stream',
                             headers={'X-Accel-Buffering': 'no'})


@app.get('/healthz')
def healthz():
    try:
        db.one('SELECT 1')
    except pymysql.err.Error:
        return Response('DB ERROR', status_code=503)
    return Response('OK' if broker.connected else 'BROKER ERROR',
                    status_code=200 if broker.connected else 503)


@app.get('/')
def index():
    return FileResponse(STATIC / 'index.html')


app.mount('/static', StaticFiles(directory=STATIC), name='static')
