# Making each stack run on Vercel

Vercel detects most frameworks by itself: `vercel link`, then `vercel deploy --prod`.

| Project | What to change |
|---|---|
| Plain HTML/CSS/JS | Nothing. |
| Vite, CRA, Astro static, Hugo, etc. | Nothing; check the build output directory. Server code goes in `/api`. |
| Next.js | Use the vault in route handlers, server actions and server components (Node runtime, not Edge). Pages showing vault data: `export const dynamic = 'force-dynamic'`. |
| SvelteKit, Nuxt, Astro SSR, Remix | Add the framework's Vercel adapter if it needs one; use the vault only in server code. |
| Express, Hono | `export default app` (remove `app.listen` in production). |
| FastAPI, Flask | Expose `app` from `app.py`; list packages in `requirements.txt`. |
| Django | Point an entrypoint at the WSGI app; no SQLite. Heavy ORM use means a real database. |
| Go | Handler functions in `/api/*.go`. |
| Rails, Laravel, Spring, .NET, Docker images | Not a good fit. Say so. |

## Plain functions (no framework)

`api/todos.mjs`:

```js
import { vaultFromEnv } from '../lib/vault.mjs';
import { verifySession, COOKIE } from '../lib/auth.mjs';

const signedIn = (request) =>
  verifySession(request.headers.get('cookie')?.match(new RegExp(`${COOKIE}=([^;]+)`))?.[1]);

export async function GET(request) {
  if (!signedIn(request)) return new Response('sign in', { status: 401 });
  return Response.json(await vaultFromEnv().get('todos', []));
}
```

## FastAPI

`app.py`, with `vault.py` beside it and `fastapi` + `cryptography` in `requirements.txt`:

```python
from fastapi import FastAPI
from vault import vault_from_env

app = FastAPI()

@app.get("/api/visits")          # plain def: the vault is synchronous
def visits():
    return {"visits": vault_from_env().update("visits", lambda n: n + 1, 0)}
```

## Moving existing data in
Write a short script that reads the old SQLite/JSON data and calls `vault.set(section, data)`,
then run it once with `zerobill.py run my-app -- node migrate.mjs`.

## User files
`ref = await vault.putFile(bytes)` (Python `put_file`), keep `ref` in a section, serve with
`getFile(ref)` from a signed-in route. Under 4.5 MB per request.
