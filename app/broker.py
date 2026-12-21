"""The app's one MQTT connection: records locations and manages device logins.

Logins and permissions use Mosquitto's dynamic security plugin, driven over its
$CONTROL topic.
"""
import json
import logging
import queue
import threading
import uuid

import paho.mqtt.client as mqtt

from . import config, db

log = logging.getLogger('uvicorn.error')
CONTROL = '$CONTROL/dynamic-security/v1'
RESPONSE = CONTROL + '/response'
APP_ROLE = 'map-app'


class BrokerError(Exception):
    pass


def _acl(acltype, topic, allow=True, priority=1):
    return {'acltype': acltype, 'topic': topic, 'allow': allow, 'priority': priority}


class Broker:
    def __init__(self, on_location):
        self.on_location = on_location
        self.connected = False
        self._pending = {}
        self._incoming = queue.Queue(maxsize=10000)
        self.client = mqtt.Client(mqtt.CallbackAPIVersion.VERSION2)
        self.client.username_pw_set(config.MQTT_USERNAME, config.MQTT_PASSWORD)
        self.client.on_connect = self._on_connect
        self.client.on_disconnect = self._on_disconnect
        self.client.on_message = self._on_message

    def start(self):
        self.client.connect_async(config.MQTT_BROKER, config.MQTT_PORT, 60)
        self.client.loop_start()
        threading.Thread(target=self._record, daemon=True).start()

    def stop(self):
        self.client.disconnect()
        self.client.loop_stop()

    def _on_connect(self, client, userdata, flags, reason, properties):
        if reason.is_failure:
            log.error('MQTT connection refused: %s', reason)
            return
        client.subscribe([(RESPONSE, 1), ('owntracks/+/+', 1)])
        threading.Thread(target=self._bootstrap, daemon=True).start()

    def _on_disconnect(self, client, userdata, flags, reason, properties):
        self.connected = False

    def _on_message(self, client, userdata, message):
        # Runs on the MQTT thread: hand off, never block here
        if message.topic == RESPONSE:
            for response in json.loads(message.payload).get('responses', []):
                waiter = self._pending.get(response.get('correlationData'))
                if waiter:
                    waiter.put(response)
        elif not message.retain:
            try:
                self._incoming.put_nowait((message.topic, message.payload))
            except queue.Full:
                log.error('Dropping a location: the database is not keeping up')

    def _record(self):
        while True:
            topic, payload = self._incoming.get()
            try:
                data = json.loads(payload)
                if isinstance(data, dict) and data.get('_type') == 'location':
                    _, user, device = topic.split('/')
                    self.on_location(user, device, data)
            except Exception:
                log.exception('Could not record a message on %s', topic)

    def _bootstrap(self):
        """Give the app's own login permission to read locations and send commands."""
        try:
            self._command('createRole', ignore=('already exists',), rolename=APP_ROLE, acls=[
                _acl('subscribePattern', 'owntracks/#'),
                _acl('publishClientSend', 'owntracks/+/+/cmd')])
            # Changing its own roles makes the broker drop this connection once;
            # the reconnect then finds the role already there.
            self._command('addClientRole', ignore=('already', 'Internal error'),
                          username=config.MQTT_USERNAME, rolename=APP_ROLE)
            self.client.subscribe('owntracks/+/+', 1)
            self.connected = True
            self.sync_all()
        except BrokerError as error:
            log.warning('Broker setup incomplete: %s', error)

    def _command(self, command, ignore=(), **fields):
        key = uuid.uuid4().hex
        waiter = self._pending[key] = queue.Queue()
        try:
            self.client.publish(CONTROL, json.dumps(
                {'commands': [{'command': command, 'correlationData': key, **fields}]}), qos=1)
            response = waiter.get(timeout=5)
        except queue.Empty:
            raise BrokerError('The broker did not answer. Is dynamic security enabled?')
        finally:
            del self._pending[key]
        error = response.get('error')
        if error and not any(text in error for text in ignore):
            raise BrokerError(f'{command}: {error}')

    # Device logins -------------------------------------------------------

    @staticmethod
    def username(device_id):
        return f'dev-{device_id}'

    def _role_acls(self, device, members):
        own = f"owntracks/{device['ot_user']}/{device['device']}"
        acls = [_acl('publishClientSend', own), _acl('publishClientSend', own + '/#'),
                # Subscribing to the wildcard is allowed; delivery is limited below
                _acl('subscribePattern', 'owntracks/+/+'),
                _acl('subscribePattern', own + '/cmd'),
                _acl('publishClientReceive', own + '/cmd', priority=10),
                _acl('publishClientReceive', 'owntracks/#', allow=False, priority=0)]
        acls += [_acl('publishClientReceive', f"owntracks/{m['ot_user']}/{m['device']}", priority=5)
                 for m in members]
        return acls

    def sync_account(self, account_id):
        """Each device may receive the locations of its own account only."""
        members = db.query('SELECT * FROM devices WHERE account_id = %s', (account_id,))
        for device in members:
            name = self.username(device['id'])
            acls = self._role_acls(device, members)
            self._command('createRole', ignore=('already exists',), rolename=name)
            self._command('modifyRole', rolename=name, acls=acls)

    def sync_all(self):
        for account in db.query('SELECT id FROM accounts'):
            self.sync_account(account['id'])

    def set_login(self, device_id, password):
        name = self.username(device_id)
        self._command('createClient', ignore=('already exists',), username=name,
                      password=password, roles=[{'rolename': name}])
        self._command('setClientPassword', username=name, password=password)

    def remove_login(self, device_id):
        name = self.username(device_id)
        self._command('deleteClient', ignore=('not found',), username=name)
        self._command('deleteRole', ignore=('not found',), rolename=name)

    def request_location(self, device):
        topic = f"owntracks/{device['ot_user']}/{device['device']}/cmd"
        self.client.publish(topic, json.dumps({'_type': 'cmd', 'action': 'reportLocation'}), qos=1)
