# Telegram bots on Vercel

Serverless cannot poll. Telegram calls your URL instead (a webhook). Every webhook must:

1. check the `X-Telegram-Bot-Api-Secret-Token` header against `TG_WEBHOOK_SECRET`;
2. check the sender, if the bot is private (anyone can message a bot);
3. return 200 quickly. A non-200 makes Telegram resend the same update.

`api/telegram.mjs`:

```js
import { telegram, vaultFromEnv } from '../lib/vault.mjs';

export async function POST(request) {
  if (request.headers.get('x-telegram-bot-api-secret-token') !== process.env.TG_WEBHOOK_SECRET)
    return new Response('no', { status: 401 });
  const { message } = await request.json();
  if (!message?.text || String(message.chat.id) !== process.env.TG_ALERT_CHAT_ID) return new Response('ok');
  try {
    const notes = await vaultFromEnv().update('notes', (n) => [...n, message.text], []);
    await telegram('sendMessage', { chat_id: message.chat.id, text: `Saved. ${notes.length} notes.` });
  } catch (error) {
    console.error(error.message); // still 200, or Telegram retries forever
  }
  return new Response('ok');
}
```

Deploy, then `zerobill.py webhook my-app https://<domain>/api/telegram`.

`TG_ALERT_CHAT_ID` is the owner's chat. For a group of friends, keep an allow list in your
own variable. For a public bot, skip the check and do not store strangers' data in the vault.

## Existing bot libraries
Keep the handlers, replace only the startup.

- **grammY:** `export const POST = webhookCallback(bot, 'std/http', { secretToken: process.env.TG_WEBHOOK_SECRET })`
- **Telegraf:** `await bot.handleUpdate(await request.json())` after checking the header.
- **python-telegram-bot:** build the `Application` without an updater; in the route, check the header,
  then `async with application: await application.process_update(Update.de_json(body, application.bot))`.
- **aiogram:** `await dp.feed_webhook_update(bot, body)` after checking the header.

A library that reads `BOT_TOKEN` can be given `os.environ["TG_BOT_TOKEN"]`.
