# Contributing

Thanks for considering a contribution.

## Dev setup

```bash
git clone https://github.com/<your-user>/imap-migrator.git
cd imap-migrator
docker compose up --build
# UI at http://localhost:5000
```

Code changes in `app/` trigger a rebuild on next `up --build`.

## Guidelines

- Open an issue first for non-trivial changes.
- Keep PRs focused — one feature or fix per PR.
- Follow [Conventional Commits](https://www.conventionalcommits.org/) for messages (`feat:`, `fix:`, `docs:`, `chore:`...).
- Don't commit anything from `data/` — it may contain credentials.

## Reporting bugs

Open an [issue](../../issues) with reproduction steps, expected vs actual behaviour, and relevant log excerpts (redact credentials).
