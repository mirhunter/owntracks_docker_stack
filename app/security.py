import hashlib
import hmac
import secrets
import time

SESSION_SECONDS = 30 * 86400
MIN_PASSWORD = 10
MAX_FAILURES = 10
FAILURE_WINDOW = 15 * 60
_failures = {}  # client address -> times of recent failed logins


def _scrypt(password, salt):
    return hashlib.scrypt(password.encode(), salt=salt, n=2**15, r=8, p=1, maxmem=2**26)


def hash_password(password):
    salt = secrets.token_bytes(16)
    return f"{salt.hex()}${_scrypt(password, salt).hex()}"


def check_password(password, stored):
    salt, digest = stored.split('$')
    return hmac.compare_digest(_scrypt(password, bytes.fromhex(salt)).hex(), digest)


# Checked for unknown usernames so that timing does not reveal which exist
DUMMY_HASH = hash_password(secrets.token_hex(16))


def token_hash(token):
    return hashlib.sha256(token.encode()).hexdigest()


def throttled(address):
    recent = [t for t in _failures.get(address, []) if t > time.time() - FAILURE_WINDOW]
    _failures[address] = recent
    return len(recent) >= MAX_FAILURES


def record_failure(address):
    _failures.setdefault(address, []).append(time.time())
