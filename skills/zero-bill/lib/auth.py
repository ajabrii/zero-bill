"""Single-owner login: an scrypt password hash and an HMAC-signed session cookie. Stdlib only."""
import base64
import hashlib
import hmac
import os
import time

COOKIE = "zb_session"
DAYS = 30


def _derive(password, salt, n, r, p):
    return hashlib.scrypt(password.encode(), salt=salt, n=n, r=r, p=p, maxmem=256 * n * r, dklen=32)


def hash_password(password):
    salt = os.urandom(16)
    key = _derive(password, salt, 2**15, 8, 1)
    return "$".join(["scrypt", str(2**15), "8", "1",
                     base64.b64encode(salt).decode(), base64.b64encode(key).decode()])


def verify_password(password, stored=None):
    parts = (stored or os.environ.get("APP_PASSWORD_HASH", "")).split("$")
    if len(parts) != 6 or parts[0] != "scrypt":
        return False
    key = _derive(password, base64.b64decode(parts[4]), *map(int, parts[1:4]))
    return hmac.compare_digest(key, base64.b64decode(parts[5]))


def _mac(secret, payload):
    digest = hmac.new(secret.encode(), payload.encode(), hashlib.sha256).digest()
    return base64.urlsafe_b64encode(digest).decode().rstrip("=")


def sign_session(secret=None):
    secret = secret or os.environ.get("SESSION_SECRET", "")
    if len(secret) < 32:
        raise RuntimeError("SESSION_SECRET must be at least 32 characters.")
    payload = f"v1.{int((time.time() + DAYS * 86400) * 1000)}"
    return f"{payload}.{_mac(secret, payload)}"


def verify_session(token, secret=None):
    secret = secret or os.environ.get("SESSION_SECRET", "")
    parts = (token or "").split(".")
    if len(secret) < 32 or len(parts) != 3 or parts[0] != "v1" or not parts[1].isdigit():
        return False
    if int(parts[1]) <= time.time() * 1000:
        return False
    return hmac.compare_digest(parts[2].encode(), _mac(secret, f"v1.{parts[1]}").encode())


def session_cookie(token):
    return f"{COOKIE}={token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age={DAYS * 86400}"


def verify_bearer(header, secret=None):
    """Constant-time check for `Authorization: Bearer <secret>` (cron jobs, scripts)."""
    secret = secret or os.environ.get("CRON_SECRET", "")
    if not secret or not (header or "").startswith("Bearer "):
        return False
    return hmac.compare_digest(header[7:].encode(), secret.encode())
