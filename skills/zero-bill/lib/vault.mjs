// zero-bill vault: an encrypted key/value store kept in a private Telegram channel.
// No dependencies. Node 18+. Same on-disk format as vault.py.
//
// Every save uploads a new document; the pinned document is the index. Old
// messages stay in the channel as history (unpin the newest index to roll back).
import { createCipheriv, createDecipheriv, randomBytes } from 'node:crypto';
import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import path from 'node:path';

const MAGIC = Buffer.from('ZBV1');
const INDEX_NAME = 'index.sealed';
// Bots can upload 50 MB but only download 20 MB, so anything larger could never be read back.
const MAX_BYTES = 19 * 1024 * 1024;
const ATTEMPTS = 4;

export class ConflictError extends Error {
  constructor() {
    super('Someone else saved first.');
    this.name = 'ConflictError';
  }
}

export function seal(plain, key, label) {
  const iv = randomBytes(12);
  const cipher = createCipheriv('aes-256-gcm', key, iv);
  cipher.setAAD(Buffer.from(label));
  const body = Buffer.concat([cipher.update(plain), cipher.final()]);
  return Buffer.concat([MAGIC, iv, cipher.getAuthTag(), body]);
}

export function open(sealed, key, label) {
  if (!sealed.subarray(0, 4).equals(MAGIC)) throw new Error('Not a zero-bill file.');
  const decipher = createDecipheriv('aes-256-gcm', key, sealed.subarray(4, 16));
  decipher.setAAD(Buffer.from(label));
  decipher.setAuthTag(sealed.subarray(16, 32));
  return Buffer.concat([decipher.update(sealed.subarray(32)), decipher.final()]);
}

export async function telegram(method, body, { token = process.env.TG_BOT_TOKEN, apiBase = process.env.TG_API_BASE || 'https://api.telegram.org' } = {}) {
  if (!token) throw new Error('TG_BOT_TOKEN is not set.');
  const isForm = body instanceof FormData;
  for (let attempt = 0; ; attempt++) {
    const response = await fetch(`${apiBase}/bot${token}/${method}`, {
      method: 'POST',
      headers: isForm ? undefined : { 'content-type': 'application/json' },
      body: isForm ? body : JSON.stringify(body ?? {}),
      cache: 'no-store',
    });
    const reply = await response.json();
    if (reply.ok) return reply.result;
    const wait = reply.parameters?.retry_after ?? 1;
    if (reply.error_code === 429 && attempt < 2 && wait <= 15) {
      await new Promise((r) => setTimeout(r, wait * 1000));
      continue;
    }
    throw new Error(`Telegram ${method} failed: ${reply.description ?? response.status}`);
  }
}

class TelegramBackend {
  constructor({ token, chatId, apiBase }) {
    if (!chatId) throw new Error('TG_STORE_CHAT_ID is not set.');
    this.chatId = chatId;
    this.api = { token: token ?? process.env.TG_BOT_TOKEN, apiBase: apiBase ?? process.env.TG_API_BASE ?? 'https://api.telegram.org' };
  }

  async readIndex() {
    const chat = await telegram('getChat', { chat_id: this.chatId }, this.api);
    const pinned = chat.pinned_message;
    if (!pinned) return null;
    // Treating a stray pin as "empty" would make the next save wipe everything.
    if (pinned.document?.file_name !== INDEX_NAME) {
      throw new Error('The newest pinned message in the storage channel is not a zero-bill index. Unpin it.');
    }
    return { version: String(pinned.message_id), ref: pinned.document.file_id };
  }

  async readBlob(ref) {
    const file = await telegram('getFile', { file_id: ref }, this.api);
    const response = await fetch(`${this.api.apiBase}/file/bot${this.api.token}/${file.file_path}`, { cache: 'no-store' });
    if (!response.ok) throw new Error(`Telegram download failed: ${response.status}`);
    return Buffer.from(await response.arrayBuffer());
  }

  async send(filename, data) {
    const form = new FormData();
    form.set('chat_id', String(this.chatId));
    form.set('disable_notification', 'true');
    form.set('document', new Blob([new Uint8Array(data)]), filename);
    return telegram('sendDocument', form, this.api);
  }

  async putBlob(data) {
    return (await this.send('blob.sealed', data)).document.file_id;
  }

  async publishIndex(data, base) {
    const current = await this.readIndex();
    if ((current?.version ?? null) !== base) throw new ConflictError();
    const message = await this.send(INDEX_NAME, data);
    await telegram('pinChatMessage', { chat_id: this.chatId, message_id: message.message_id, disable_notification: true }, this.api);
    return { version: String(message.message_id), ref: message.document.file_id };
  }
}

/** Local development: the same store as plain files on disk. */
class FileBackend {
  constructor(dir) {
    this.dir = dir;
  }

  async readIndex() {
    try {
      return JSON.parse(await readFile(path.join(this.dir, 'head.json'), 'utf8'));
    } catch (error) {
      if (error.code === 'ENOENT') return null;
      throw error;
    }
  }

  readBlob(ref) {
    return readFile(path.join(this.dir, ref));
  }

  async putBlob(data) {
    const ref = randomBytes(12).toString('hex');
    await mkdir(this.dir, { recursive: true });
    await writeFile(path.join(this.dir, ref), data);
    return ref;
  }

  async publishIndex(data, base) {
    const current = await this.readIndex();
    if ((current?.version ?? null) !== base) throw new ConflictError();
    const ref = await this.putBlob(data);
    const head = { version: ref, ref };
    await writeFile(path.join(this.dir, 'head.tmp'), JSON.stringify(head));
    await rename(path.join(this.dir, 'head.tmp'), path.join(this.dir, 'head.json'));
    return head;
  }
}

export class Vault {
  constructor(backend, key) {
    this.backend = backend;
    this.key = key;
    this.queue = Promise.resolve();
  }

  async #index() {
    const head = await this.backend.readIndex();
    if (!head) return { version: null, sections: {} };
    const index = JSON.parse(open(await this.backend.readBlob(head.ref), this.key, 'index').toString('utf8'));
    return { version: head.version, sections: index.sections };
  }

  async #load(ref, label) {
    return open(await this.backend.readBlob(ref), this.key, label);
  }

  /** The stored JSON value, or `fallback` when the section has never been saved. */
  async get(name, fallback = null) {
    const { sections } = await this.#index();
    return sections[name] ? JSON.parse((await this.#load(sections[name], name)).toString('utf8')) : fallback;
  }

  /**
   * Read, change, save. `change` gets the current value and returns the new one.
   * It can run more than once after a conflict, so keep side effects out of it.
   */
  update(name, change, fallback = null) {
    // One save at a time per instance, or two requests would overwrite each other.
    const run = this.queue.then(() => this.#update(name, change, fallback));
    this.queue = run.catch(() => {});
    return run;
  }

  set(name, value) {
    return this.update(name, () => value);
  }

  async #update(name, change, fallback) {
    for (let attempt = 1; ; attempt++) {
      const { version, sections } = await this.#index();
      const text = sections[name] ? (await this.#load(sections[name], name)).toString('utf8') : null;
      const next = await change(text === null ? structuredClone(fallback) : JSON.parse(text));
      const nextText = JSON.stringify(next);
      if (nextText === undefined) throw new Error('A section value must be JSON-serialisable.');
      if (nextText === text) return next; // unchanged: don't spend a message
      const data = seal(Buffer.from(nextText), this.key, name);
      if (data.length > MAX_BYTES) throw new Error(`Section "${name}" is over 19 MB. Split it.`);
      const ref = await this.backend.putBlob(data);
      const index = { v: 1, sections: { ...sections, [name]: ref } };
      try {
        await this.backend.publishIndex(seal(Buffer.from(JSON.stringify(index)), this.key, 'index'), version);
        return next;
      } catch (error) {
        if (!(error instanceof ConflictError) || attempt >= ATTEMPTS) throw error;
        await new Promise((r) => setTimeout(r, 50 * attempt + Math.random() * 100));
      }
    }
  }

  /** Store raw bytes (an image, a PDF). Keep the returned ref inside a section. */
  async putFile(bytes) {
    const data = seal(Buffer.from(bytes), this.key, 'file');
    if (data.length > MAX_BYTES) throw new Error('Files are limited to 19 MB.');
    return this.backend.putBlob(data);
  }

  getFile(ref) {
    return this.#load(ref, 'file');
  }

  /** Names of every saved section (for backups). */
  async names() {
    return Object.keys((await this.#index()).sections);
  }
}

/** A vault configured from the environment. STORE_BACKEND=file keeps data on local disk. */
export function vaultFromEnv(env = process.env) {
  const key = Buffer.from(env.STORE_KEY ?? '', 'base64');
  if (key.length !== 32) throw new Error('STORE_KEY must be 32 random bytes, base64-encoded.');
  const backend = env.STORE_BACKEND === 'file'
    ? new FileBackend(env.STORE_DIR || '.data')
    : new TelegramBackend({ token: env.TG_BOT_TOKEN, chatId: env.TG_STORE_CHAT_ID, apiBase: env.TG_API_BASE });
  return new Vault(backend, key);
}

/** Message yourself from the app. Returns false instead of throwing, so an alert never breaks a request. */
export async function notify(text, chatId = process.env.TG_ALERT_CHAT_ID) {
  if (!chatId) return false;
  try {
    await telegram('sendMessage', { chat_id: chatId, text: String(text).slice(0, 4096) });
    return true;
  } catch (error) {
    console.error('[notify]', error.message);
    return false;
  }
}
