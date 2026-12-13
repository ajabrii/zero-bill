<div align="center">

<img src="art/banner.gif" width="900" alt="zero-bill: ship your app, pay nothing">

**[Website](https://zero-bill-iota.vercel.app)** · **[Install](#install)** · **[Limits](skills/zero-bill/references/limits.md)**

</div>

Host almost any small app for **$0 a month**. Vercel's free plan runs it, a private Telegram
channel stores its data (encrypted), and a Telegram bot sends you alerts.

It is an agent skill: your coding agent reads your project, tells you whether it fits,
adapts it, and deploys it.

<img src="art/flow.gif" width="900" alt="A save travels from your app on Vercel, gets encrypted, and lands in a Telegram chat">

## Install

Claude Code:

```
/plugin marketplace add ajabrii/zero-bill
/plugin install zero-bill@zero-bill
```

Other agents (Codex, Cursor, and others that read `SKILL.md`):

```
npx skills add ajabrii/zero-bill
```

Then open your project and say: **"Host this app for free with zero-bill."**

You need: a free [Vercel](https://vercel.com) account, Telegram, Node 18+ (for the Vercel CLI,
`npm i -g vercel`) and Python 3.9+ (for the setup script).

## What's inside

| Path | What it is |
|---|---|
| `skills/zero-bill/SKILL.md` | Instructions the agent follows |
| `skills/zero-bill/lib/` | Encrypted Telegram storage and login helpers, JavaScript and Python |
| `skills/zero-bill/scripts/zerobill.py` | Connects Telegram, makes keys, sets Vercel variables, backs up |
| `skills/zero-bill/references/` | Stacks, bots, login, scheduling, limits, troubleshooting |

The libraries work without an agent too: copy them into your project.

## Read this before trusting it with data

- Vercel's Hobby plan is for **non-commercial** use.
- Telegram is not a database. No durability guarantee, no atomic writes, about 10 saves a minute.
  Good for personal and small-group apps; see [limits](skills/zero-bill/references/limits.md).
- Keep `STORE_KEY` somewhere safe. Without it nothing can be decrypted.
- Not affiliated with Vercel or Telegram. Follow their terms.

## Tests

```
pip install cryptography
python3 -m unittest discover -s tests
```

The tests run against a fake Telegram server, with no account needed.

<div align="center"><img src="art/deployed.gif" width="900" alt="Deployed: free"></div>

MIT licence. The animations are made with [pixelfx](https://github.com/patch-gg/pixelfx) (MIT,
© Patch and Hugo Duprez); `art/make.mjs` renders them.
