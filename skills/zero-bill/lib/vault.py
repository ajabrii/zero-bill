"""zero-bill vault: an encrypted key/value store kept in a private Telegram channel.

Needs one package: cryptography. Same format as vault.mjs. Synchronous, so it
works in Flask, FastAPI (plain `def` routes), Django or a bare function.
"""
import base64
import json
import os
import random
import threading
import time
import urllib.error
import urllib.request
import uuid

MAGIC = b"ZBV1"
INDEX_NAME = "index.sealed"
# Bots can upload 50 MB but only download 20 MB, so anything larger could never be read back.
MAX_BYTES = 19 * 1024 * 1024
ATTEMPTS = 4


class ConflictError(Exception):
    def __init__(self):
        super().__init__("Someone else saved first.")


def _aes(key):
    from cryptography.hazmat.primitives.ciphers.aead import AESGCM
    return AESGCM(key)


def seal(plain, key, label):
    iv = os.urandom(12)
    out = _aes(key).encrypt(iv, plain, label.encode())  # ciphertext + 16-byte tag
    return MAGIC + iv + out[-16:] + out[:-16]


def open_sealed(sealed, key, label):
    if sealed[:4] != MAGIC:
        raise ValueError("Not a zero-bill file.")
    return _aes(key).decrypt(sealed[4:16], sealed[32:] + sealed[16:32], label.encode())


def _api_base():
    return os.environ.get("TG_API_BASE") or "https://api.telegram.org"


def _multipart(fields, filename, data):
    boundary = uuid.uuid4().hex
    parts = [f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode()
             for k, v in fields.items()]
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="document"; filename="{filename}"\r\n'
                 'Content-Type: application/octet-stream\r\n\r\n'.encode() + data + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    return b"".join(parts), f"multipart/form-data; boundary={boundary}"


def telegram(method, body=None, token=None, file=None):
    """Call the Bot API. `file` is (filename, bytes) for sendDocument."""
    token = token or os.environ.get("TG_BOT_TOKEN")
    if not token:
        raise RuntimeError("TG_BOT_TOKEN is not set.")
    if file:
        payload, content_type = _multipart(body or {}, *file)
    else:
        payload, content_type = json.dumps(body or {}).encode(), "application/json"
    for attempt in range(3):
        request = urllib.request.Request(f"{_api_base()}/bot{token}/{method}", payload,
                                         {"Content-Type": content_type})
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                reply = json.load(response)
        except urllib.error.HTTPError as error:
            reply = json.load(error)
        if reply.get("ok"):
            return reply["result"]
        wait = (reply.get("parameters") or {}).get("retry_after", 1)
        if reply.get("error_code") == 429 and attempt < 2 and wait <= 15:
            time.sleep(wait)
            continue
        # The URL carries the token, so it is deliberately left out of the message.
        raise RuntimeError(f"Telegram {method} failed: {reply.get('description')}")


class TelegramBackend:
    def __init__(self, token, chat_id):
        if not chat_id:
            raise RuntimeError("TG_STORE_CHAT_ID is not set.")
        self.token, self.chat_id = token, chat_id

    def read_index(self):
        pinned = telegram("getChat", {"chat_id": self.chat_id}, self.token).get("pinned_message")
        if not pinned:
            return None
        document = pinned.get("document") or {}
        # Treating a stray pin as "empty" would make the next save wipe everything.
        if document.get("file_name") != INDEX_NAME:
            raise RuntimeError("The newest pinned message in the storage channel is not a zero-bill index. Unpin it.")
        return {"version": str(pinned["message_id"]), "ref": document["file_id"]}

    def read_blob(self, ref):
        info = telegram("getFile", {"file_id": ref}, self.token)
        with urllib.request.urlopen(f"{_api_base()}/file/bot{self.token}/{info['file_path']}", timeout=30) as response:
            return response.read()

    def _send(self, filename, data):
        return telegram("sendDocument", {"chat_id": self.chat_id, "disable_notification": "true"},
                        self.token, (filename, data))

    def put_blob(self, data):
        return self._send("blob.sealed", data)["document"]["file_id"]

    def publish_index(self, data, base):
        current = self.read_index()
        if (current and current["version"]) != base:
            raise ConflictError()
        message = self._send(INDEX_NAME, data)
        telegram("pinChatMessage", {"chat_id": self.chat_id, "message_id": message["message_id"],
                                    "disable_notification": True}, self.token)


class FileBackend:
    """Local development: the same store as plain files on disk."""

    def __init__(self, directory):
        self.dir = directory

    def read_index(self):
        try:
            with open(os.path.join(self.dir, "head.json"), encoding="utf-8") as handle:
                return json.load(handle)
        except FileNotFoundError:
            return None

    def read_blob(self, ref):
        with open(os.path.join(self.dir, ref), "rb") as handle:
            return handle.read()

    def put_blob(self, data):
        ref = uuid.uuid4().hex
        os.makedirs(self.dir, exist_ok=True)
        with open(os.path.join(self.dir, ref), "wb") as handle:
            handle.write(data)
        return ref

    def publish_index(self, data, base):
        current = self.read_index()
        if (current and current["version"]) != base:
            raise ConflictError()
        ref = self.put_blob(data)
        temp = os.path.join(self.dir, "head.tmp")
        with open(temp, "w", encoding="utf-8") as handle:
            json.dump({"version": ref, "ref": ref}, handle)
        os.replace(temp, os.path.join(self.dir, "head.json"))


class Vault:
    def __init__(self, backend, key):
        self.backend, self.key = backend, key
        self.lock = threading.Lock()

    def _index(self):
        head = self.backend.read_index()
        if not head:
            return None, {}
        raw = open_sealed(self.backend.read_blob(head["ref"]), self.key, "index")
        return head["version"], json.loads(raw)["sections"]

    def _load(self, ref, label):
        return open_sealed(self.backend.read_blob(ref), self.key, label)

    def get(self, name, fallback=None):
        """The stored JSON value, or `fallback` when the section has never been saved."""
        _, sections = self._index()
        return json.loads(self._load(sections[name], name)) if name in sections else fallback

    def update(self, name, change, fallback=None):
        """Read, change, save. `change` can run again after a conflict: no side effects in it."""
        with self.lock:
            for attempt in range(1, ATTEMPTS + 1):
                version, sections = self._index()
                old = self._load(sections[name], name) if name in sections else None
                current = json.loads(old) if old is not None else json.loads(json.dumps(fallback))
                value = change(current)
                new = json.dumps(value, separators=(",", ":"), ensure_ascii=False).encode()
                if new == old:
                    return value
                data = seal(new, self.key, name)
                if len(data) > MAX_BYTES:
                    raise ValueError(f'Section "{name}" is over 19 MB. Split it.')
                index = {"v": 1, "sections": {**sections, name: self.backend.put_blob(data)}}
                try:
                    self.backend.publish_index(seal(json.dumps(index).encode(), self.key, "index"), version)
                    return value
                except ConflictError:
                    if attempt == ATTEMPTS:
                        raise
                    time.sleep(0.05 * attempt + random.random() / 10)

    def set(self, name, value):
        return self.update(name, lambda _: value)

    def put_file(self, data):
        """Store raw bytes (an image, a PDF). Keep the returned ref inside a section."""
        sealed = seal(data, self.key, "file")
        if len(sealed) > MAX_BYTES:
            raise ValueError("Files are limited to 19 MB.")
        return self.backend.put_blob(sealed)

    def get_file(self, ref):
        return self._load(ref, "file")

    def names(self):
        return list(self._index()[1])


def vault_from_env(env=None):
    """A vault configured from the environment. STORE_BACKEND=file keeps data on local disk."""
    env = os.environ if env is None else env
    key = base64.b64decode(env.get("STORE_KEY", ""))
    if len(key) != 32:
        raise RuntimeError("STORE_KEY must be 32 random bytes, base64-encoded.")
    if env.get("STORE_BACKEND") == "file":
        return Vault(FileBackend(env.get("STORE_DIR") or ".data"), key)
    return Vault(TelegramBackend(env.get("TG_BOT_TOKEN"), env.get("TG_STORE_CHAT_ID")), key)


def notify(text, chat_id=None):
    """Message yourself from the app. Returns False instead of raising."""
    chat_id = chat_id or os.environ.get("TG_ALERT_CHAT_ID")
    if not chat_id:
        return False
    try:
        telegram("sendMessage", {"chat_id": chat_id, "text": str(text)[:4096]})
        return True
    except Exception as error:  # an alert must never break the request
        print("[notify]", error)
        return False
