---
name: zero-bill
description: Use when someone wants to host, deploy or put an app, website, API, dashboard or Telegram bot online for free, has no money for a server or database, asks for "free hosting", "Vercel free tier", "free database", "use Telegram as storage", or wants a side project reachable from their phone without paying.
---

# zero-bill: Vercel runs it, Telegram remembers it

Vercel's free Hobby plan runs the code. A private Telegram channel holds the data, encrypted. A Telegram bot sends alerts and can be the app's UI. Cost: $0, no card.

**Core principle:** check the app fits before touching it, add only the parts it needs, and never let a secret into the chat.

## 1. Check the fit FIRST

Read the project, then tell the user plainly which of these apply.

| The app... | Verdict |
|---|---|
| is a static site or SPA | Vercel only. No Telegram needed. |
| has a backend in Node, Python or Go, answering requests | Fits |
| saves modest data, one user or a small trusted group | Fits: use the vault |
| is a Telegram bot using long polling | Fits after converting to a webhook (`references/bots.md`) |
| needs relational queries, many writers, or public sign-ups | Host on Vercel, use a real free database (Neon, Supabase, Turso). Not the vault. |
| writes more than ~10 times a minute | Vault is too slow. Real database. |
| makes money or runs ads | Hobby forbids it. Say so; Pro or another host. |
| needs an always-on process, its own WebSocket server, GPU, Docker, or work over 300 s | Does not fit. Say so and suggest an alternative. |

Do not force an app in. A clear "this part will not work, because X" is a correct outcome.
Details and numbers: `references/limits.md`.

## 2. Adapt the app

Pick only what it needs:

- **Run on Vercel:** `references/stacks.md` (Next.js, Vite, static, Python, Express, Go, others).
- **Data:** copy `lib/vault.mjs` (+ `vault.d.mts` for TypeScript) or `lib/vault.py` into the project. `vault.py` needs `cryptography` in `requirements.txt`. Replace SQLite, JSON files and in-memory state: Vercel's disk does not persist.
- **Login:** anything showing personal data needs one. `lib/auth.mjs` / `lib/auth.py`, see `references/auth.md`.
- **Scheduled jobs:** `references/scheduling.md`.
- **Bot:** `references/bots.md`.

```js
import { vaultFromEnv, notify } from './lib/vault.mjs';
const vault = vaultFromEnv();
await vault.update('todos', (todos) => [...todos, 'ship it'], []);
await notify('Todo added');
```

```python
from vault import vault_from_env, notify
vault = vault_from_env()
vault.update("todos", lambda todos: todos + ["ship it"], [])
```

A section (`'todos'`) is one JSON document. Use one per feature so saves stay small. Create the vault inside a request or lazily, not where a build step would run it without env vars.

Run it locally with `STORE_BACKEND=file` and `STORE_KEY=$(openssl rand -base64 32)` before connecting Telegram.

## 3. Connect Telegram and deploy

`ZB=<this skill's folder>/scripts/zerobill.py`. App names are lowercase-with-dashes.

**The user runs these two in their own terminal** (they prompt for secrets). Give them the exact commands:

```bash
python3 $ZB init my-app        # bot token from @BotFather; --no-store = alerts/bot only, --no-alerts = storage only
python3 $ZB password my-app    # only if the app has a login
```

Then you run:

```bash
vercel link                    # user runs `vercel login` first if needed
python3 $ZB push my-app        # copies variables to Vercel, values never printed
vercel deploy --prod
python3 $ZB webhook my-app https://<domain>/api/telegram   # bots only
python3 $ZB doctor my-app
```

Use `python3 $ZB run my-app -- <command>` to run anything locally with real variables, and `set my-app NAME` for the app's own API keys (user runs it).

## 4. Verify, then hand over

Open the deployed URL. Save something, reload, confirm it is still there, and check a new document appeared in the channel. Then tell the user:

- the URL;
- to copy `STORE_KEY` from `~/.config/zero-bill/<app>/env` into a password manager (lose it, lose the data);
- never delete the bot (stored files are only readable by the bot that uploaded them) or pin other messages in the channel;
- `backup my-app out.json` exports everything.

## Rules

| Rule | Why |
|---|---|
| Never ask for a token or password in chat, never `cat` the env file | Chats are logged. `names` lists what is configured. |
| Never regenerate `STORE_KEY` | Existing data becomes unreadable. |
| One channel per app; never reuse a channel holding other data | The newest pin is the database. |
| One webhook per bot; one bot per bot-app | `setWebhook` replaces the previous one. |
| Ask before deploying to production the first time | It publishes the app to the internet. |

Problems: `references/troubleshooting.md`.
