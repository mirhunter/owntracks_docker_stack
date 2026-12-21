#!/bin/sh
# On first start, create the dynamic security file with the app's admin login.
set -eu
file=/mosquitto/data/dynamic-security.json
if [ ! -f "$file" ]; then
  : "${MQTT_USERNAME:?set MQTT_USERNAME}" "${MQTT_PASSWORD:?set MQTT_PASSWORD}"
  mosquitto_ctrl dynsec init "$file" "$MQTT_USERNAME" "$MQTT_PASSWORD"
fi
chown -R mosquitto:mosquitto /mosquitto/data
exec /usr/sbin/mosquitto -c /mosquitto/config/mosquitto.conf
