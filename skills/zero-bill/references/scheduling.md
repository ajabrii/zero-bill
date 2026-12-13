# Scheduled jobs and reminders

Guard every scheduled endpoint: `verifyBearer(request.headers.get('authorization'))`
(Python `auth.verify_bearer`). Let the path through any login middleware.

## Once a day: Vercel cron
`vercel.json`; Vercel sends `Authorization: Bearer $CRON_SECRET` itself.

```json
{ "crons": [{ "path": "/api/daily", "schedule": "0 8 * * *" }] }
```
Times are UTC. The export must be `GET`.

## More often: GitHub Actions
`.github/workflows/tick.yml`; add `CRON_SECRET` as a repository secret.

```yaml
on:
  schedule: [{ cron: '*/15 * * * *' }]
jobs:
  tick:
    runs-on: ubuntu-latest
    steps:
      - run: curl -fsS -H "Authorization: Bearer $S" https://<domain>/api/tick
        env: { S: '${{ secrets.CRON_SECRET }}' }
```
Runs can be late by several minutes; private repos have a monthly minutes allowance, and
GitHub pauses schedules on inactive public repos. Record what was sent so a repeat is harmless.

## Exact times
Vercel Workflow (`sleep` until a moment) or a free external cron service.
