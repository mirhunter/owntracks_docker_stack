# Agent instructions

Guidance for AI coding agents working in this repository. Read [README.md](README.md) for the
architecture and configuration, and [CONTRIBUTING.md](CONTRIBUTING.md) for the contribution steps.

## Layout

- `app/main.py`: web API, live updates, roles; `app/broker.py`: MQTT and device logins
- `app/db.py`: schema and migrations; `app/static/`: the web page (no build step)
- `broker/`: Mosquitto configuration and first-run setup
- `docker-compose.yml`, plus the optional `docker-compose.traefik.yml`

## Checks

There is no test suite or CI. Run what applies to your change:

```
docker compose --env-file .env.example config -q
docker compose up -d --build
```

A successful build does not show that the stack works. Say what you did and did not run.

## Things to know

- The app runs as a single process: live-update listeners and rate limits are in memory.
- Every query and endpoint must be limited to the signed-in user's account.
- Changing who can receive what means updating the broker roles in `app/broker.py`.
- Put page text in with DOM text nodes, never as HTML.
- A new setting goes in `docker-compose.yml` and `.env.example`.
- A schema change needs a migration in `app/db.py` for existing databases.

## Rules

- Never commit `.env`, credentials, certificates, private hostnames or real location data.
- Do not add default credentials.
- Do not commit or delete the runtime directories `mysql/`, `mosquitto/` and `letsencrypt/`.
- This repository is public.
