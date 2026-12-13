# Troubleshooting

Start with `zerobill.py doctor <app>` and `vercel logs <url>`.

| Symptom | Fix |
|---|---|
| `STORE_KEY must be 32 random bytes` | Variables not on Vercel: `push`, then **redeploy**. |
| `chat not found` | Wrong `TG_STORE_CHAT_ID`, or the bot was removed from the channel. |
| `not enough rights` when pinning | Give the bot "Edit messages of others" in the channel. |
| `newest pinned message ... is not a zero-bill index` | Someone pinned something else: unpin it. |
| Decrypt / "unable to authenticate data" error | `STORE_KEY` differs from the one that wrote the data. |
| `Too Many Requests` | Saving too often. Batch writes or move to a database. |
| Data vanished after restart | Something still writes to local disk, or `STORE_BACKEND=file` is set on Vercel. |
| Bot silent | `doctor` shows the last webhook error; 401 means the secret differs, redeploy after `push`. |
| `init` times out | The code must be posted in the channel / sent to the bot, after the bot was added. |
| `Conflict: can't use getUpdates` | The bot has a webhook or another program is polling it. Use a new bot. |
| Stale page in Next.js | Add `export const dynamic = 'force-dynamic'`. |
