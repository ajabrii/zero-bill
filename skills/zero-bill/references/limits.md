# Limits (checked December 2026; platforms change them, so confirm if one matters)

## Vercel Hobby
- Free, **personal and non-commercial use only**.
- Function duration: 300 s maximum.
- Request and response body: 4.5 MB. Upload larger files some other way.
- Cron jobs: at most once a day each, fired some time within the hour.
- Filesystem is read-only except `/tmp`, which is temporary.
- No long-running processes; no memory shared between requests you can rely on.

## Telegram Bot API
- A bot can download files up to **20 MB** (upload 50 MB). The vault caps at 19 MB.
- About 20 messages a minute per channel. One save is two messages, so about **10 saves a minute**.
- A read is 3-5 API calls, a few hundred ms. Fine for personal apps, slow for busy ones.
  Batch: put what a page needs in one section.
- A European Vercel region (`"regions": ["fra1"]` in `vercel.json`) shortens the round trips.

## The vault itself
- Encrypted with AES-256-GCM before upload; Telegram sees sizes and timing, not content.
- Saves in one server instance queue up. Two *different* instances saving in the same
  fraction of a second can still lose one of the writes: Telegram has no atomic
  compare-and-swap. Fine for one person or a few friends; not for money or inventory.
- Old versions stay in the channel. Rollback: unpin the newest pinned message.
- Telegram makes no durability promise for this use. Run `backup` now and then.
