# Login

One owner (or friends sharing a password). For real user accounts use a proper auth
provider and a real database.

- `zerobill.py password my-app` stores an scrypt hash in `APP_PASSWORD_HASH`.
- Protect **every** page and API route that reads or writes data, not only the pages.
- The cookie is `Secure`; browsers accept it on `localhost` too.
- Vercel functions can't rate-limit reliably in memory, so require a long password
  (Vercel's Firewall can add a rate limit rule on the login path).

```js
import { verifyPassword, signSession, sessionCookie } from '../lib/auth.mjs';

export async function POST(request) {              // api/login.mjs
  const { password } = await request.json();
  if (!(await verifyPassword(String(password)))) return new Response('wrong password', { status: 401 });
  return new Response('ok', { headers: { 'set-cookie': sessionCookie(signSession()) } });
}
```

```python
from fastapi import Depends, HTTPException, Request, Response
import auth

def signed_in(request: Request):
    if not auth.verify_session(request.cookies.get(auth.COOKIE)):
        raise HTTPException(401)

@app.post("/api/login")
def login(body: dict, response: Response):
    if not auth.verify_password(str(body.get("password", ""))):
        raise HTTPException(401)
    response.headers["set-cookie"] = auth.session_cookie(auth.sign_session())

@app.get("/api/private", dependencies=[Depends(signed_in)])
def private(): ...
```

Next.js: check `verifySession(request.cookies.get(COOKIE)?.value)` in `proxy.ts`
(`middleware.ts` before Next 16, with `runtime: 'nodejs'`) and again in server actions.
