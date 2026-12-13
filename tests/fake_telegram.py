"""An in-process stand-in for the Bot API, just big enough for the tests."""
import json
import threading
import uuid
from email.parser import BytesParser
from email.policy import default
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

TOKEN, CHANNEL, ME = "123:TEST", -1001, 42


class Fake:
    def __init__(self):
        self.files, self.docs, self.pins, self.updates, self.sent, self.calls = {}, {}, [], [], [], []
        self.next_id, self.rate_limit, self.webhook = 0, 0, ""
        self.rights = {"can_post_messages": True, "can_edit_messages": True}
        self.lock = threading.Lock()
        fake = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def reply(self, body, status=200):
                raw = body if isinstance(body, bytes) else json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

            def do_GET(self):
                data = fake.files.get(self.path.rsplit("/", 1)[-1])
                self.reply(data, 200) if data is not None else self.reply({"ok": False}, 404)

            def do_POST(self):
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                kind = self.headers.get("Content-Type", "")
                params, upload = {}, None
                if "multipart" in kind:
                    message = BytesParser(policy=default).parsebytes(b"Content-Type: " + kind.encode() + b"\r\n\r\n" + raw)
                    for part in message.iter_parts():
                        name = part.get_param("name", header="content-disposition")
                        if part.get_filename():
                            upload = (part.get_filename(), part.get_payload(decode=True))
                        else:
                            params[name] = part.get_payload(decode=True).decode()
                else:
                    params = json.loads(raw or b"{}")
                if not self.path.startswith(f"/bot{TOKEN}/"):
                    return self.reply({"ok": False, "description": "Unauthorized"}, 401)
                method = self.path.split("/")[-1]
                with fake.lock:
                    fake.calls.append(method)
                    if fake.rate_limit:
                        fake.rate_limit -= 1
                        return self.reply({"ok": False, "error_code": 429, "parameters": {"retry_after": 0}}, 429)
                    result = fake.handle(method, params, upload)
                self.reply({"ok": True, "result": result})

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_address[1]}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    def handle(self, method, params, upload):
        if method == "getMe":
            return {"id": 7, "username": "test_bot"}
        if method == "getWebhookInfo":
            return {"url": self.webhook}
        if method == "setWebhook":
            self.webhook = params["url"]
            return True
        if method == "getUpdates":
            return [u for u in self.updates if u["update_id"] >= params.get("offset", 0)]
        if method == "getChatMember":
            return {"status": "administrator", **self.rights}
        if method == "getChat":
            return {"id": CHANNEL, **({"pinned_message": self.docs[max(self.pins)]} if self.pins else {})}
        if method == "sendMessage":
            self.sent.append((int(params["chat_id"]), params["text"]))
            return {"message_id": 1}
        if method == "sendDocument":
            self.next_id += 1
            file_id = uuid.uuid4().hex
            self.files[file_id] = upload[1]
            self.docs[self.next_id] = {"message_id": self.next_id,
                                       "document": {"file_id": file_id, "file_name": upload[0]}}
            return self.docs[self.next_id]
        if method == "pinChatMessage":
            self.pins.append(int(params["message_id"]))
            return True
        if method == "getFile":
            return {"file_path": f"documents/{params['file_id']}"}
        raise AssertionError(method)

    def post_code(self, code):
        self.updates += [
            {"update_id": 1, "channel_post": {"chat": {"id": CHANNEL, "type": "channel"}, "text": code}},
            {"update_id": 2, "message": {"chat": {"id": ME, "type": "private"}, "text": code}},
        ]

    def close(self):
        self.server.shutdown()
        self.server.server_close()
