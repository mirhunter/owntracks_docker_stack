"""Build an OwnTracks configuration for one device."""
import base64
import io
import json
import secrets

import segno

from . import config


def otrc(device, password, host):
    base = f"owntracks/{device['ot_user']}/{device['device']}"
    name = f"dev-{device['id']}"
    return {
        '_type': 'configuration',
        'mode': 0,  # MQTT
        'host': config.MQTT_PUBLIC_HOST or host,
        'port': config.MQTT_PUBLIC_PORT,
        'tls': config.MQTT_PUBLIC_TLS,
        'ws': False,
        'auth': True,
        'username': name,
        'password': password,
        'clientId': name,
        'deviceId': device['device'],
        'tid': device['tid'],
        'pubTopicBase': base,
        'sub': True,
        'subTopic': f'owntracks/+/+ {base}/cmd',
        'cmd': True,
        'monitoring': 1,
    }


def new_password():
    return secrets.token_urlsafe(18)


def inline_link(configuration):
    encoded = base64.b64encode(json.dumps(configuration).encode()).decode()
    return f'owntracks:///config?inline={encoded}'


def qr_svg(text):
    out = io.BytesIO()
    segno.make(text, error='l').save(out, kind='svg', border=4, light='#fff', omitsize=True)
    return out.getvalue().decode()
