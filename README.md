# owntracks_docker_stack

A self-hosted [OwnTracks](https://owntracks.org/) back end with a live map, as a Docker Compose
stack. The map blends from a flat map into a globe as you zoom out.

```
 OwnTracks app <--MQTT--> Mosquitto <--> app (Python) <--> MySQL
                                            |
                                    browser (live map)
```

## Features

- Light and dark mode, following the device's setting or chosen with the button in the panel.
- Live map: positions are pushed to the browser as they arrive; click a device for its last 24 hours.
- Accounts (households) with their own users and devices. An account sees only its own.
- Phone setup by QR code (one use, 15 minutes) or `.otrc` file.
- A separate broker login per device. A device can publish only its own topic and receives
  only its account's locations.

## Setup

1. Copy the template and replace every `change-me`:

   ```
   cp .env.example .env
   ```

2. Start it:

   ```
   docker compose up -d --build
   ```

3. Open `http://localhost:8080`. **The first visitor creates the global administrator**, so do
   this before anyone else can reach the page, or set `SETUP_TOKEN` in `.env` first.

4. Under **Manage**, add a device, then use **Set up phone** on the Devices panel.

For HTTPS and MQTT over TLS through an existing Traefik (with a `traefik` network, `websecure`
and `mqtts` entry points and a `letsencrypt` resolver), set `MAP_HOSTNAME`,
`PUBLIC_URL=https://<hostname>`, `MQTT_PUBLIC_HOST=<hostname>`, `MQTT_PUBLIC_PORT=8883`,
`MQTT_PUBLIC_TLS=true` and `MQTT_BIND=127.0.0.1`, then run:

```
docker compose -f docker-compose.yml -f docker-compose.traefik.yml up -d --build
```

## Roles

```
 Role           Can do
 -------------  -----------------------------------------------------------
 Member         See the account's devices and history, request a location
 Account admin  Also manage the account's users and devices
 Global admin   Everything, in every account; create and delete accounts
```

## Configuration

`.env.example` lists and explains every setting.

## Upgrading from the recorder-only version

- The `recorder` and `apache` services are replaced by `app`, and `/status.php` by `/healthz`.
- The broker now uses `broker/mosquitto.conf` with dynamic security. Old broker users and
  `mosquitto/config/` are not used: add each phone as a device and set it up again.
- The `locations` table is kept. A global admin who adds a device with the same person and
  device names sees its earlier history.
- MySQL is no longer published on the host.
- The stack now pins MySQL 8.4. If your data was created by a newer MySQL, set the
  `db` image in `docker-compose.yml` to match before starting.

## Security notes

- `.env` holds credentials and is gitignored.
- Plain MQTT (port 1883) sends passwords and locations unencrypted. Use TLS across any
  untrusted network.
- Serve the web page over HTTPS when it is reachable from the internet.
- Browsers load map tiles from the servers in `MAP_STYLE_URL` and `MAP_STYLE_DARK_URL` (default
  [OpenFreeMap](https://openfreemap.org/)), which therefore sees the areas being viewed. The same goes for the server in
  `MAP_SATELLITE_URL`, if you turn on the satellite view.
- Deleting a device also deletes its broker login and location history.

## License

MIT, see `LICENSE`.
