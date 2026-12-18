#!/bin/sh
# Build the recorder image and run it standalone.
# Settings come from an env file (default: ./.env, see .env.example); nothing is hard-coded here.
set -eu

ENV_FILE="${1:-.env}"

if [ ! -f "$ENV_FILE" ]; then
  echo "Missing $ENV_FILE. Copy .env.example to .env and fill it in." >&2
  exit 1
fi
if grep -Eq '^(MYSQL_PASSWORD|MQTT_PASSWORD|MYSQL_ROOT_PASSWORD)=(change-me|)$' "$ENV_FILE"; then
  echo "$ENV_FILE still has a placeholder or empty password. Set real values first." >&2
  exit 1
fi

docker build -t owntracks-mqtt-mysql .

docker run \
  --name owntracks-mqtt-container \
  --restart=always \
  --env-file "$ENV_FILE" \
  owntracks-mqtt-mysql
