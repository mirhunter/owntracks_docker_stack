# owntracks_docker_stack

A small [OwnTracks](https://owntracks.org/) back end as a Docker Compose stack: an MQTT broker
receives location updates from the OwnTracks apps, a Python recorder writes them to MySQL, and
a PHP container serves a health endpoint for the database.

```
 OwnTracks app --MQTT--> Mosquitto --> recorder (Python) --> MySQL
                                                              ^
                                       apache/PHP status.php -+  (health check)
```

## What is in the repo

```
 Path                                Role
 ----------------------------------  ---------------------------------------------
 docker-compose.yml                  mysql, mosquitto, apache/php, recorder
 recorder/owntracks_mqtt_to_mysql.py subscribes to owntracks/+/+, inserts locations
 Dockerfile                          builds the recorder image (owntracks-mqtt-mysql)
 www/status.php                      returns 200 "OK" if the DB accepts a login, else 503
 build_deploy.sh                     builds and runs the recorder alone, from an env file
 .env.example                        template for the real, gitignored .env
```

The map web page itself is not part of this repo; `www/` only holds the status endpoint.

## Setup

1. Copy the template and edit it. Change every password and host:

   ```
   cp .env.example .env
   ```

2. Build the recorder image (the compose file uses it by name):

   ```
   docker build -t owntracks-mqtt-mysql .
   ```

3. Put your Mosquitto configuration in `mosquitto/config/`, replace the `map.domain.tld`
   host rules in `docker-compose.yml`, and make sure the external Docker network `traefik`
   exists (or remove the Traefik labels if you do not use it).

4. Start it:

   ```
   docker compose up -d
   ```

`build_deploy.sh` is an alternative for running only the recorder against an existing
broker and database: `./build_deploy.sh [env-file]`. It refuses to run while the env file
still holds a placeholder password.

## Configuration

All settings are environment variables, read from `.env` by Compose.

```
 Variable             Meaning
 -------------------  ----------------------------------------------------------
 TZ                   Time zone for the containers
 MYSQL_HOST           Database host the recorder connects to
 MYSQL_DATABASE       Database name (default owntracks)
 MYSQL_USER           Database user. Required, no default.
 MYSQL_PASSWORD       Database password. Required, no default.
 MYSQL_ROOT_PASSWORD  Root password for the bundled MySQL container
 MQTT_BROKER          Broker host the recorder subscribes to
 MQTT_PORT            Broker port (default 1883)
 MQTT_USERNAME        Broker user
 MQTT_PASSWORD        Broker password
 WEB_DOCUMENT_ROOT    Document root inside the PHP container
 PHP_MEMORY_LIMIT     PHP memory limit
```

The recorder exits with an error if `MYSQL_USER` or `MYSQL_PASSWORD` is not set; there are
no built-in default credentials.

## Security notes

- `.env` holds credentials and is gitignored. Only `.env.example` (placeholders) is tracked.
- `docker-compose.yml` publishes MySQL on host port 3306 on every interface. If nothing outside
  the host needs it, change it to `127.0.0.1:3306:3306` or remove the `ports:` entry; the
  other containers reach the database over the internal `backend` network.
- The recorder connects to MQTT without TLS by default (port 1883). Use the broker's TLS
  listener (8883) for anything that crosses an untrusted network.
- `www/status.php` needs no login and only reports `OK` or `DB ERROR`.

## License

MIT, see `LICENSE`.
