# Agent instructions

Guidance for AI coding agents working in this repository. Read [README.md](README.md) for the
architecture and configuration, and [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution steps.

## Layout

- `docker-compose.yml`: MySQL (`db`), Mosquitto (`mqtt`), PHP (`apache`) and `recorder`
- `recorder/owntracks_mqtt_to_mysql.py`: MQTT subscriber that writes to MySQL
- `Dockerfile`: builds the recorder image, `owntracks-mqtt-mysql`
- `www/status.php`: database health check; the map web page is not in this repository
- `build_deploy.sh`: runs only the recorder against an existing broker and database

## Checks

There is no test suite or CI. Run what applies to your change:

```
docker compose --env-file .env.example config -q
docker build -t owntracks-mqtt-mysql .
sh -n build_deploy.sh
```

A successful parse or build does not show that the stack works. Say what you did and did not run.

## Things to know

- Compose uses the recorder image by name and does not build it. Rebuild after editing `recorder/`.
- A service reads only the variables listed in its `environment:` block.
- A service with no `networks:` entry cannot reach the services on `backend` by name.
- A new setting goes in `docker-compose.yml`, `.env.example` and the table in `README.md`.
- Health check commands must exist inside that service's image.
- The recorder creates the `locations` table only if it is missing. A column change needs a
  migration for existing databases.

## Rules

- Never commit `.env`, credentials, certificates, private hostnames or real location data.
- Do not add default credentials.
- Do not commit or delete the runtime directories `mysql/`, `mosquitto/` and `letsencrypt/`.
- This repository is public.
