import os


def require(name):
    """Credentials must be set explicitly: no built-in defaults."""
    value = os.environ.get(name, '')
    if not value:
        raise SystemExit(f"{name} is not set (see .env.example)")
    return value


def flag(name):
    return os.environ.get(name, '').lower() in ('1', 'true', 'yes')


MYSQL_HOST = os.environ.get('MYSQL_HOST') or 'db'
MYSQL_DATABASE = os.environ.get('MYSQL_DATABASE') or 'owntracks'
MYSQL_USER = require('MYSQL_USER')
MYSQL_PASSWORD = require('MYSQL_PASSWORD')

MQTT_BROKER = os.environ.get('MQTT_BROKER') or 'mqtt'
MQTT_PORT = int(os.environ.get('MQTT_PORT') or 1883)
MQTT_USERNAME = require('MQTT_USERNAME')
MQTT_PASSWORD = require('MQTT_PASSWORD')

# What a phone is told to connect to
MQTT_PUBLIC_HOST = os.environ.get('MQTT_PUBLIC_HOST', '')
MQTT_PUBLIC_PORT = int(os.environ.get('MQTT_PUBLIC_PORT') or 8883)
MQTT_PUBLIC_TLS = flag('MQTT_PUBLIC_TLS')

PUBLIC_URL = os.environ.get('PUBLIC_URL', '').rstrip('/')
SETUP_TOKEN = os.environ.get('SETUP_TOKEN', '')
MAP_STYLE_URL = os.environ.get('MAP_STYLE_URL') or 'https://tiles.openfreemap.org/styles/liberty'
MAP_STYLE_DARK_URL = os.environ.get('MAP_STYLE_DARK_URL') or 'https://tiles.openfreemap.org/styles/dark'
# Raster tiles for the satellite view ({z}/{x}/{y}); blank hides the button
MAP_SATELLITE_URL = os.environ.get('MAP_SATELLITE_URL', '')
MAP_SATELLITE_ATTRIBUTION = os.environ.get('MAP_SATELLITE_ATTRIBUTION', '')
MAP_SATELLITE_MAX_ZOOM = int(os.environ.get('MAP_SATELLITE_MAX_ZOOM') or 16)
