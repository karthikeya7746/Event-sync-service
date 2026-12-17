# Browser verification

Optional local tooling used to verify the Docker-served UI against the supplied datasets.
It is **not** part of the production application and must not be added to `frontend/package.json`.

## Prerequisites

- Docker Compose app running and healthy on port 8000:

```bash
docker compose up --build
```

- Node.js 20+ available on the PATH.

## One-time Playwright setup

From the project folder:

```bash
cd verification/playwright-runner
npm ci
npx playwright install chromium
cd ../..
```

`verification/playwright-runner/package.json` and `package-lock.json` pin Playwright for this runner only.
`node_modules/` under that folder is gitignored.

## Run

From the project folder:

```bash
node verification/browser-verify.mjs
```

Optional: point at another origin with `APP_URL` (default `http://localhost:8000`):

```bash
APP_URL=http://127.0.0.1:8000 node verification/browser-verify.mjs
```

## Outputs (gitignored)

| Path | Contents |
|---|---|
| `verification/screenshots/` | PNG captures from the run |
| `verification/browser-verify-report.json` | Pass/fail results |

Paths inside the script are resolved relative to the script file.
