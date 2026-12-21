import time
from contextlib import contextmanager

import pymysql

from . import config

SCHEMA = [
    """CREATE TABLE IF NOT EXISTS accounts (
        id INT AUTO_INCREMENT PRIMARY KEY,
        name VARCHAR(100) NOT NULL UNIQUE)""",
    """CREATE TABLE IF NOT EXISTS users (
        id INT AUTO_INCREMENT PRIMARY KEY,
        account_id INT NOT NULL,
        username VARCHAR(64) NOT NULL UNIQUE,
        password_hash VARCHAR(255) NOT NULL,
        role ENUM('member','admin','global') NOT NULL DEFAULT 'member',
        FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE)""",
    """CREATE TABLE IF NOT EXISTS sessions (
        token_hash CHAR(64) PRIMARY KEY,
        user_id INT NOT NULL,
        expires_at BIGINT NOT NULL,
        FOREIGN KEY (user_id) REFERENCES users(id) ON DELETE CASCADE)""",
    """CREATE TABLE IF NOT EXISTS devices (
        id INT AUTO_INCREMENT PRIMARY KEY,
        account_id INT NOT NULL,
        ot_user VARCHAR(32) NOT NULL,
        device VARCHAR(32) NOT NULL,
        label VARCHAR(100) NOT NULL,
        tid VARCHAR(2) NOT NULL,
        color CHAR(7) NOT NULL,
        history_from BIGINT NOT NULL DEFAULT 0,
        UNIQUE KEY (ot_user, device),
        FOREIGN KEY (account_id) REFERENCES accounts(id) ON DELETE CASCADE)""",
    """CREATE TABLE IF NOT EXISTS provision_tokens (
        token_hash CHAR(64) PRIMARY KEY,
        device_id INT NOT NULL,
        expires_at BIGINT NOT NULL,
        FOREIGN KEY (device_id) REFERENCES devices(id) ON DELETE CASCADE)""",
    # Holds the one row that makes first-run setup happen only once
    """CREATE TABLE IF NOT EXISTS settings (
        name VARCHAR(50) PRIMARY KEY,
        value VARCHAR(255) NOT NULL)""",
    """CREATE TABLE IF NOT EXISTS locations (
        id INT AUTO_INCREMENT PRIMARY KEY,
        `user` VARCHAR(255), `device` VARCHAR(255), `timestamp` BIGINT,
        `lat` DOUBLE, `lon` DOUBLE, `t` TEXT, `acc` INT, `batt` INT,
        `conn` VARCHAR(255), `vel` FLOAT, `alt` INT, `trigger` VARCHAR(255),
        `tid` VARCHAR(255), `cog` FLOAT, `m` TEXT, `vac` INT, `p` FLOAT,
        `ssid` VARCHAR(255), `bs` INT, `event` VARCHAR(255), `inregions` TEXT)""",
]


@contextmanager
def cursor():
    """One short-lived connection per unit of work, committed on success."""
    conn = pymysql.connect(
        host=config.MYSQL_HOST, user=config.MYSQL_USER, password=config.MYSQL_PASSWORD,
        database=config.MYSQL_DATABASE, charset='utf8mb4',
        cursorclass=pymysql.cursors.DictCursor, connect_timeout=5)
    try:
        with conn.cursor() as cur:
            yield cur
        conn.commit()
    finally:
        conn.close()


def query(sql, args=()):
    with cursor() as cur:
        cur.execute(sql, args)
        return cur.fetchall()


def one(sql, args=()):
    rows = query(sql, args)
    return rows[0] if rows else None


def execute(sql, args=()):
    with cursor() as cur:
        cur.execute(sql, args)
        return cur.lastrowid


def init(attempts=60):
    """Create the tables, waiting for the database to come up."""
    for attempt in range(attempts):
        try:
            with cursor() as cur:
                for statement in SCHEMA:
                    cur.execute(statement)
                _migrate(cur)
            return
        except pymysql.err.OperationalError:
            if attempt == attempts - 1:
                raise
            time.sleep(2)


def _migrate(cur):
    """Bring a `locations` table made by the old recorder up to date."""
    cur.execute("""SELECT DATA_TYPE AS type FROM information_schema.COLUMNS
                   WHERE TABLE_SCHEMA = DATABASE() AND TABLE_NAME = 'locations'
                   AND COLUMN_NAME = 'p'""")
    if cur.fetchone()['type'] == 'datetime':
        # OwnTracks sends `p` as air pressure, which a DATETIME column rejects
        cur.execute("SELECT COUNT(*) AS n FROM locations WHERE p IS NOT NULL")
        if cur.fetchone()['n'] == 0:
            cur.execute("ALTER TABLE locations MODIFY p FLOAT")
    cur.execute("SHOW INDEX FROM locations WHERE Key_name = 'idx_device_time'")
    if not cur.fetchall():
        cur.execute("CREATE INDEX idx_device_time ON locations (`user`, `device`, `timestamp`)")
