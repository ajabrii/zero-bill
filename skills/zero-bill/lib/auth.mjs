// Single-owner login: an scrypt password hash and an HMAC-signed session cookie. No dependencies.
import { createHash, createHmac, randomBytes, scrypt, timingSafeEqual } from 'node:crypto';

export const COOKIE = 'zb_session';
const DAYS = 30;

const derive = (password, salt, N, r, p) =>
  new Promise((resolve, reject) =>
    scrypt(password, salt, 32, { N, r, p, maxmem: 256 * N * r }, (error, key) => (error ? reject(error) : resolve(key))));

const equal = (a, b) => a.length === b.length && timingSafeEqual(a, b);

export async function hashPassword(password) {
  const salt = randomBytes(16);
  const key = await derive(password, salt, 2 ** 15, 8, 1);
  return ['scrypt', 2 ** 15, 8, 1, salt.toString('base64'), key.toString('base64')].join('$');
}

export async function verifyPassword(password, stored = process.env.APP_PASSWORD_HASH) {
  const [kind, N, r, p, salt, expected] = (stored ?? '').split('$');
  if (kind !== 'scrypt' || !expected) return false;
  const key = await derive(password, Buffer.from(salt, 'base64'), Number(N), Number(r), Number(p));
  return equal(key, Buffer.from(expected, 'base64'));
}

const mac = (secret, payload) => createHmac('sha256', secret).update(payload).digest('base64url');

export function signSession(secret = process.env.SESSION_SECRET, now = Date.now()) {
  if (!secret || secret.length < 32) throw new Error('SESSION_SECRET must be at least 32 characters.');
  const payload = `v1.${now + DAYS * 86_400_000}`;
  return `${payload}.${mac(secret, payload)}`;
}

export function verifySession(token, secret = process.env.SESSION_SECRET) {
  if (!token || !secret || secret.length < 32) return false;
  const [version, expires, signature] = token.split('.');
  if (version !== 'v1' || !signature || !(Number(expires) > Date.now())) return false;
  return equal(Buffer.from(signature), Buffer.from(mac(secret, `v1.${expires}`)));
}

export const sessionCookie = (token) =>
  `${COOKIE}=${token}; Path=/; HttpOnly; Secure; SameSite=Lax; Max-Age=${DAYS * 86_400}`;

/** Constant-time check for `Authorization: Bearer <secret>` (cron jobs, scripts). */
export function verifyBearer(header, secret = process.env.CRON_SECRET) {
  if (!secret || !header?.startsWith('Bearer ')) return false;
  const hash = (value) => createHash('sha256').update(value).digest();
  return equal(hash(header.slice(7)), hash(secret));
}
