# Contributing

Bug reports and pull requests are welcome. Please follow the [Code of Conduct](CODE_OF_CONDUCT.md).

## Reporting problems

Open an issue using one of the templates. Do not report security problems in a public
issue; see the [security policy](SECURITY.md).

Never post passwords, hostnames you want kept private, or real location data.

## Making a change

1. Fork the repository and create a branch from `main`.
2. Set up the stack as described in the [README](README.md).
3. Keep each pull request to one topic.
4. Check that the Compose file still parses:

   ```
   docker compose --env-file .env.example config -q
   ```

5. If you changed the recorder, rebuild it and confirm a location reaches the database:

   ```
   docker build -t owntracks-mqtt-mysql .
   docker compose up -d
   ```

6. Update `README.md` and `.env.example` if you add or change a setting.
7. Open a pull request and say what you tested.

Never commit `.env` or any other file holding credentials.

Contributions are licensed under the [MIT License](LICENSE).
