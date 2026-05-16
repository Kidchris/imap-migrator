# IMAP Migrator 📬

> Self-hosted web UI for bulk IMAP email migrations powered by [imapsync](https://github.com/imapsync/imapsync) — Docker-only setup.

[![Docker](https://img.shields.io/badge/docker-ready-2496ED?logo=docker&logoColor=white)](https://www.docker.com/)
[![Python](https://img.shields.io/badge/python-3.11-3776AB?logo=python&logoColor=white)](https://www.python.org/)
[![Flask](https://img.shields.io/badge/flask-3.0-000000?logo=flask&logoColor=white)](https://flask.palletsprojects.com/)
[![License: MIT](https://img.shields.io/badge/license-MIT-green.svg)](LICENSE)
[![PRs Welcome](https://img.shields.io/badge/PRs-welcome-brightgreen.svg)](docs/CONTRIBUTING.md)

![Dashboard](docs/screenshots/dashboard.png)

## Why?

`imapsync` is the gold-standard tool for moving mailboxes between IMAP servers, but its CLI gets unwieldy when you're migrating dozens of accounts. **IMAP Migrator** wraps it in a clean web UI so you can configure, run, and monitor bulk migrations from your browser — no host install beyond Docker.

## Features

- Real-time dashboard with 2s polling (no WebSocket needed)
- Multi-account parallel jobs (1–5 workers)
- CSV import for bulk account loading
- Dry-run mode for safe rehearsals
- Live log parsing (progress, errors, auth failures)
- Idempotent re-runs via `--skipcrossduplicates`
- Per-account logs persisted to disk
- Final report with CSV export
- Dark theme, single-page UI, vanilla JS

## Quick start

```bash
git clone https://github.com/Kidchris/imap-migrator.git
cd imap-migrator
docker compose up --build
# open http://localhost:5000
```

## Screenshots

| Dashboard                                    | Accounts                                   | Logs                               |
| -------------------------------------------- | ------------------------------------------ | ---------------------------------- |
| ![Dashboard](docs/screenshots/dashboard.png) | ![Accounts](docs/screenshots/accounts.png) | ![Logs](docs/screenshots/logs.png) |

## Tech stack

| Layer            | Stack                                                                                       |
| ---------------- | ------------------------------------------------------------------------------------------- |
| Backend          | Python 3.11, Flask 3                                                                        |
| Frontend         | HTML / CSS / vanilla JS, Tabler Icons                                                       |
| Migration engine | [`gilleslamiral/imapsync`](https://hub.docker.com/r/gilleslamiral/imapsync) Docker image    |
| Persistence      | JSON files on a Docker volume                                                               |
| Runtime          | Docker + Docker Compose                                                                     |

## CSV format

Import accounts via a simple CSV — one account per line:

```csv
user1@old.com,user1@new.com,password1
user2@old.com,user2@new.com,oldpass2,newpass2
```

Third field is the source password; optional fourth field is the destination password (defaults to the same if omitted).

## Project structure

```text
imap-migrator/
├── Dockerfile
├── docker-compose.yml
├── requirements.txt
├── app/
│   ├── main.py              # Flask routes
│   ├── imapsync_runner.py   # subprocess wrapper + log parser
│   ├── job_manager.py       # job state
│   └── templates/index.html # SPA UI
└── data/                    # mounted volume (config, accounts, jobs, logs)
```

## Configuration

All state lives under `./data/`, mounted as a Docker volume:

- `data/config.json` — source & destination server settings
- `data/accounts.json` — accounts to migrate
- `data/jobs.json` — job state snapshots
- `data/logs/` — one `<user>.log` per account

Everything survives container restarts.

## ⚠️ Security

- **No authentication** — bind to `localhost` only, never expose this on the public internet.
- **Passwords are stored in plain text** in `data/accounts.json`.
- The `data/` directory is git-ignored by default — keep it that way.
- Intended for local / private LAN use during one-off migrations.

## Roadmap

- Optional auth (basic / OIDC)
- Encrypted credential storage
- Multi-tenant / multi-batch support
- Prometheus metrics endpoint
- Scheduled / recurring migrations

## Contributing

PRs are welcome. For substantial changes, please open an issue first to discuss the direction. See [docs/CONTRIBUTING.md](docs/CONTRIBUTING.md).

## License

[MIT](LICENSE) © 2026 IMAP Migrator Contributors

## Acknowledgements

- [Gilles Lamiral](https://imapsync.lamiral.info/) — author of `imapsync`
- [Tabler Icons](https://tabler.io/icons) — UI iconography
- [Claude](https://claude.com/claude-code) (Anthropic) — pair-programming contributor
