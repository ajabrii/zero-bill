import base64
import json
import os
import re
import shutil
import stat
import subprocess
import sys
import tempfile
import threading
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent / "skills" / "zero-bill"
sys.path[:0] = [str(ROOT / "lib"), str(Path(__file__).parent)]

import auth  # noqa: E402
import vault  # noqa: E402
from fake_telegram import CHANNEL, ME, TOKEN, Fake  # noqa: E402

KEY = base64.b64encode(bytes(range(32))).decode()


class Base(unittest.TestCase):
    def setUp(self):
        self.fake = Fake()
        self.tmp = tempfile.mkdtemp()
        self.env = {**os.environ, "TG_API_BASE": self.fake.url, "TG_BOT_TOKEN": TOKEN,
                    "TG_STORE_CHAT_ID": str(CHANNEL), "STORE_KEY": KEY, "ZB_HOME": self.tmp}
        os.environ["TG_API_BASE"] = self.fake.url
        os.environ["TG_BOT_TOKEN"] = TOKEN

    def tearDown(self):
        self.fake.close()
        shutil.rmtree(self.tmp)

    def node(self, code):
        script = f"import {{ vaultFromEnv, notify }} from '{(ROOT / 'lib' / 'vault.mjs').as_uri()}';\n" \
                 "import * as auth from '" + (ROOT / "lib" / "auth.mjs").as_uri() + "';\n" + code
        done = subprocess.run(["node", "--input-type=module", "-e", script], env=self.env,
                              capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()


class VaultTest(Base):
    def vault(self):
        return vault.vault_from_env(self.env)

    def test_roundtrip_and_unchanged_save_sends_nothing(self):
        store = self.vault()
        self.assertEqual(store.get("notes", []), [])
        store.update("notes", lambda notes: notes + ["é ok"], [])
        before = self.fake.calls.count("sendDocument")
        store.update("notes", lambda notes: notes, [])
        self.assertEqual(self.fake.calls.count("sendDocument"), before)
        self.assertEqual(self.vault().get("notes"), ["é ok"])
        self.assertNotIn(b"ok", b"".join(self.fake.files.values()))

    def test_stray_pin_is_an_error_not_an_empty_store(self):
        self.vault().set("a", 1)
        self.fake.next_id += 1
        self.fake.docs[self.fake.next_id] = {"message_id": self.fake.next_id, "text": "hello"}
        self.fake.pins.append(self.fake.next_id)
        with self.assertRaisesRegex(RuntimeError, "Unpin"):
            self.vault().set("b", 2)

    def test_parallel_threads_lose_nothing(self):
        store = self.vault()
        threads = [threading.Thread(target=store.update, args=("n", lambda n: n + 1, 0)) for _ in range(8)]
        [t.start() for t in threads]
        [t.join() for t in threads]
        self.assertEqual(store.get("n"), 8)

    def test_rate_limit_is_retried(self):
        self.fake.rate_limit = 1
        self.vault().set("a", 1)
        self.assertEqual(self.vault().get("a"), 1)

    def test_js_and_python_share_data_and_files(self):
        store = self.vault()
        store.set("py", {"from": "python"})
        out = self.node("""
          const v = vaultFromEnv();
          const ref = await v.putFile(Buffer.from('bytes!'));
          await Promise.all([1,2,3,4,5].map(() => v.update('n', (n) => n + 1, 0)));
          await v.set('js', { ref, seen: await v.get('py') });
          console.log(JSON.stringify(await v.get('n')));
        """)
        self.assertEqual(out, "5")
        saved = store.get("js")
        self.assertEqual(saved["seen"], {"from": "python"})
        self.assertEqual(store.get_file(saved["ref"]), b"bytes!")

    def test_file_backend_in_both_languages(self):
        self.env.update(STORE_BACKEND="file", STORE_DIR=os.path.join(self.tmp, "data"), TG_BOT_TOKEN="")
        self.vault().set("a", [1])
        self.assertEqual(self.node("console.log(JSON.stringify(await vaultFromEnv().update('a', (a) => [...a, 2])))"), "[1,2]")
        self.assertEqual(self.vault().get("a"), [1, 2])
        self.assertEqual(self.fake.calls, [])

    def test_wrong_key_fails(self):
        self.vault().set("a", 1)
        self.env["STORE_KEY"] = base64.b64encode(bytes(32)).decode()
        with self.assertRaises(Exception):
            self.vault().get("a")

    def test_notify(self):
        os.environ.pop("TG_ALERT_CHAT_ID", None)
        self.assertFalse(vault.notify("x"))
        self.assertTrue(vault.notify("hi", ME))
        self.env["TG_ALERT_CHAT_ID"] = str(ME)
        self.assertEqual(self.node("console.log(await notify('yo'))"), "true")
        self.assertEqual(self.fake.sent, [(ME, "hi"), (ME, "yo")])


class AuthTest(Base):
    def test_hashes_and_sessions_work_across_languages(self):
        secret = "s" * 40
        stored = auth.hash_password("correct horse battery")
        self.assertTrue(auth.verify_password("correct horse battery", stored))
        self.assertFalse(auth.verify_password("wrong", stored))
        token = auth.sign_session(secret)
        self.assertTrue(auth.verify_session(token, secret))
        self.assertFalse(auth.verify_session(token + "x", secret))
        self.assertFalse(auth.verify_session("v1.1.abc", secret))
        self.env.update(HASH=stored, PYTOKEN=token, SESSION_SECRET=secret)
        out = self.node("""
          console.log(await auth.verifyPassword('correct horse battery', process.env.HASH),
                      auth.verifySession(process.env.PYTOKEN), auth.verifyBearer('Bearer nope', 'yes'));
          console.log(auth.signSession(), await auth.hashPassword('another-password'));
        """).split()
        self.assertEqual(out[:3], ["true", "true", "false"])
        self.assertTrue(auth.verify_session(out[3], secret))
        self.assertTrue(auth.verify_password("another-password", out[4]))


class CliTest(Base):
    def cli(self, *args, **extra):
        env = {**self.env, **extra}
        return subprocess.run([sys.executable, str(ROOT / "scripts" / "zerobill.py"), *args], env=env,
                              capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL)

    def init(self):
        env = {**self.env, "ZB_BOT_TOKEN": TOKEN, "ZB_WAIT": "30", "PYTHONUNBUFFERED": "1"}
        proc = subprocess.Popen([sys.executable, str(ROOT / "scripts" / "zerobill.py"), "init", "demo"],
                                env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
        output, posted = "", False
        for line in proc.stdout:
            output += line
            found = re.search(r"zb-[0-9a-f]{6}", line)
            if found and not posted and "send it" in line:
                self.fake.post_code(found[0])
                posted = True
        proc.wait(timeout=30)
        proc.stdout.close()
        return proc.returncode, output

    def config(self):
        path = Path(self.tmp) / "demo" / "env"
        self.assertEqual(stat.S_IMODE(path.stat().st_mode), 0o600)
        return dict(line.split("=", 1) for line in path.read_text().splitlines())

    def test_init_keeps_secrets_off_screen_and_never_rotates_the_key(self):
        code, output = self.init()
        self.assertEqual(code, 0, output)
        values = self.config()
        self.assertEqual(values["TG_STORE_CHAT_ID"], str(CHANNEL))
        self.assertEqual(values["TG_ALERT_CHAT_ID"], str(ME))
        for secret in (TOKEN, values["STORE_KEY"], values["SESSION_SECRET"]):
            self.assertNotIn(secret, output)
        self.assertEqual(self.init()[0], 0)
        self.assertEqual(self.config()["STORE_KEY"], values["STORE_KEY"])

    def test_init_refuses_weak_rights_and_busy_bots(self):
        self.fake.rights["can_edit_messages"] = False
        self.assertIn("admin", self.init()[1])
        self.fake.webhook = "https://other.example"
        self.assertIn("webhook", self.init()[1])

    def test_without_a_terminal_it_asks_the_user_to_run_it(self):
        done = self.cli("init", "demo", ZB_BOT_TOKEN="")
        self.assertNotEqual(done.returncode, 0)
        self.assertIn("run this yourself", done.stderr)

    def test_bad_app_name_and_password_and_webhook_and_run_and_backup(self):
        self.assertNotEqual(self.cli("names", "../etc").returncode, 0)
        self.assertEqual(self.init()[0], 0)
        self.assertEqual(self.cli("password", "demo", ZB_PASSWORD="long enough pw").returncode, 0)
        self.assertTrue(auth.verify_password("long enough pw", self.config()["APP_PASSWORD_HASH"]))
        self.assertEqual(self.cli("webhook", "demo", "https://x.vercel.app/api/telegram").returncode, 0)
        ran = self.cli("run", "demo", "--local", "--", sys.executable, "-c",
                       "import os; print(os.environ['STORE_BACKEND'])")
        self.assertEqual(ran.stdout.strip(), "file")
        vault.vault_from_env({**self.env, **self.config()}).set("todo", ["a"])
        out = os.path.join(self.tmp, "backup.json")
        self.assertEqual(self.cli("backup", "demo", out).returncode, 0)
        self.assertEqual(json.loads(Path(out).read_text()), {"todo": ["a"]})
        doctor = self.cli("doctor", "demo")
        self.assertIn("vault readable", doctor.stdout, doctor.stderr)

    def test_push_sends_values_on_stdin_only(self):
        self.assertEqual(self.init()[0], 0)
        project = Path(self.tmp) / "project"
        (project / ".vercel").mkdir(parents=True)
        (project / ".vercel" / "project.json").write_text("{}")
        bin_dir = Path(self.tmp) / "bin"
        bin_dir.mkdir()
        fake = bin_dir / "vercel"
        fake.write_text('#!/bin/sh\necho "$*" >> calls\ncat >/dev/null\n')
        fake.chmod(0o755)
        done = self.cli("push", "demo", "--dir", str(project), PATH=f"{bin_dir}:{os.environ['PATH']}")
        self.assertEqual(done.returncode, 0, done.stderr)
        calls = (project / "calls").read_text()
        self.assertIn("env add STORE_KEY production --force", calls)
        self.assertNotIn(self.config()["STORE_KEY"], calls + done.stdout)


if __name__ == "__main__":
    unittest.main()
