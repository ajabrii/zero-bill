#!/usr/bin/env python3
"""zero-bill setup tool. Secrets live in ~/.config/zero-bill/<app>/env and are never printed."""
import argparse
import getpass
import json
import os
import re
import secrets
import subprocess
import sys
import time
from base64 import b64encode
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "lib"))
import auth  # noqa: E402
import vault  # noqa: E402


def die(message):
    sys.exit(f"error: {message}")


def env_path(app):
    if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", app):
        die("app name: lowercase letters, digits and dashes only")
    home = os.environ.get("ZB_HOME") or Path.home() / ".config" / "zero-bill"
    return Path(home) / app / "env"


def load(app, required=True):
    path = env_path(app)
    if not path.exists():
        if required:
            die(f"no config for '{app}'. Run: zerobill.py init {app}")
        return {}
    lines = path.read_text(encoding="utf-8").splitlines()
    return dict(line.split("=", 1) for line in lines if "=" in line and not line.startswith("#"))


def save(app, values):
    path = env_path(app)
    path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
    handle = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        out.writelines(f"{k}={v}\n" for k, v in values.items())
    os.chmod(path, 0o600)


def secret_input(prompt, env_name):
    if os.environ.get(env_name):
        return os.environ[env_name].strip()
    if not sys.stdin.isatty():
        die(f"run this yourself in a terminal (it asks for a secret): {' '.join(sys.argv)}")
    return getpass.getpass(prompt).strip()


def wait_for_chats(token, code, need_channel, need_private):
    """Watch for the one-time code, so only chats the owner controls get connected."""
    channel = private = None
    offset = 0
    deadline = time.time() + int(os.environ.get("ZB_WAIT", "300"))
    while time.time() < deadline:
        updates = vault.telegram("getUpdates", {"offset": offset, "timeout": 5,
                                                "allowed_updates": ["message", "channel_post"]}, token)
        for update in updates:
            offset = update["update_id"] + 1
            post, message = update.get("channel_post"), update.get("message")
            if post and code in post.get("text", ""):
                channel = post["chat"]["id"]
                print("  found the storage channel")
            if message and message["chat"]["type"] == "private" and code in message.get("text", ""):
                private = message["chat"]["id"]
                print("  found your chat for alerts")
        if (channel or not need_channel) and (private or not need_private):
            return channel, private
        if not updates:
            time.sleep(1)
    die("timed out waiting for the code. Run init again.")


def check_channel(token, bot_id, channel, have_key):
    member = vault.telegram("getChatMember", {"chat_id": channel, "user_id": bot_id}, token)
    if not (member.get("can_post_messages") and member.get("can_edit_messages")):
        die("make the bot a channel admin with 'Post messages' and 'Edit messages of others' (needed to pin)")
    pinned = vault.telegram("getChat", {"chat_id": channel}, token).get("pinned_message")
    if pinned:
        if (pinned.get("document") or {}).get("file_name") != vault.INDEX_NAME:
            die("that channel already has a pinned message. Use a new, empty channel.")
        if not have_key:
            die("that channel already holds another vault. Use one channel per app.")


def cmd_init(args):
    values = load(args.app, required=False)
    token = values.get("TG_BOT_TOKEN") or secret_input("Bot token from @BotFather (hidden): ", "ZB_BOT_TOKEN")
    bot = vault.telegram("getMe", token=token)
    print(f"bot: @{bot['username']}")
    need_channel = not args.no_store and "TG_STORE_CHAT_ID" not in values
    need_private = not args.no_alerts and "TG_ALERT_CHAT_ID" not in values
    if need_channel or need_private:
        if vault.telegram("getWebhookInfo", token=token).get("url"):
            die("this bot already has a webhook (another app is using it). Create a new bot.")
        code = f"zb-{secrets.token_hex(3)}"
        print("\nIn Telegram:")
        if need_channel:
            print(f"  1. Create a new PRIVATE channel, add @{bot['username']} as admin, then post: {code}")
        if need_private:
            print(f"  2. Open @{bot['username']}, press Start, then send it: {code}")
        print("\nwaiting...", flush=True)
        channel, private = wait_for_chats(token, code, need_channel, need_private)
        if channel:
            check_channel(token, bot["id"], channel, "STORE_KEY" in values)
            values["TG_STORE_CHAT_ID"] = str(channel)
        if private:
            values["TG_ALERT_CHAT_ID"] = str(private)
    values["TG_BOT_TOKEN"] = token
    # Never regenerate: a new STORE_KEY makes everything already stored unreadable.
    values.setdefault("STORE_KEY", b64encode(secrets.token_bytes(32)).decode())
    for name in ("SESSION_SECRET", "CRON_SECRET", "TG_WEBHOOK_SECRET"):
        values.setdefault(name, secrets.token_hex(32))
    save(args.app, values)
    if values.get("TG_ALERT_CHAT_ID"):
        vault.telegram("sendMessage", {"chat_id": values["TG_ALERT_CHAT_ID"],
                                       "text": f"zero-bill: '{args.app}' is connected."}, token)
    print(f"\nsaved {env_path(args.app)} (readable only by you)")
    print("BACK UP STORE_KEY in a password manager: without it the data cannot be read.")


def cmd_names(args):
    print("\n".join(load(args.app)))


def cmd_set(args):
    if not re.fullmatch(r"[A-Z][A-Z0-9_]*", args.name):
        die("variable names are UPPER_SNAKE_CASE")
    values = load(args.app, required=False)
    values[args.name] = secret_input(f"{args.name} (hidden): ", "ZB_VALUE")
    save(args.app, values)
    print(f"set {args.name}")


def cmd_password(args):
    password = secret_input("New app password (hidden): ", "ZB_PASSWORD")
    if len(password) < 10:
        die("use at least 10 characters")
    values = load(args.app, required=False)
    values["APP_PASSWORD_HASH"] = auth.hash_password(password)
    values.setdefault("SESSION_SECRET", secrets.token_hex(32))
    save(args.app, values)
    print("set APP_PASSWORD_HASH")


def cmd_push(args):
    values = load(args.app)
    if not (Path(args.dir) / ".vercel" / "project.json").exists():
        die(f"link the project first: cd {args.dir} && vercel link")
    for name, value in values.items():
        result = subprocess.run(["vercel", "env", "add", name, "production", "--force"],
                                input=value, text=True, cwd=args.dir, capture_output=True)
        if result.returncode:
            die(f"vercel env add {name} failed: {result.stderr.replace(value, '***').strip()}")
        print(f"pushed {name}")
    print("now redeploy: vercel deploy --prod")


def cmd_webhook(args):
    values = load(args.app)
    if not args.url.startswith("https://"):
        die("the webhook URL must be https")
    vault.telegram("setWebhook", {"url": args.url, "secret_token": values["TG_WEBHOOK_SECRET"],
                                  "allowed_updates": ["message", "callback_query"]}, values["TG_BOT_TOKEN"])
    print(f"webhook -> {args.url}")


def cmd_run(args):
    command = args.command
    if not command:
        die("usage: zerobill.py run <app> [--local] -- <command>")
    env = {**os.environ, **load(args.app)}
    if args.local:
        env["STORE_BACKEND"] = "file"
    os.execvpe(command[0], command, env)


def cmd_doctor(args):
    values = load(args.app)
    token = values.get("TG_BOT_TOKEN", "")
    print(f"ok  bot @{vault.telegram('getMe', token=token)['username']}")
    channel = values.get("TG_STORE_CHAT_ID")
    if channel:
        bot = vault.telegram("getMe", token=token)
        check_channel(token, bot["id"], channel, True)
        print("ok  storage channel and admin rights")
        try:
            names = vault.vault_from_env({**values, "STORE_BACKEND": ""}).names()
            print(f"ok  vault readable, {len(names)} section(s)")
        except ImportError:
            print("--  install 'cryptography' to verify the vault decrypts")
    hook = vault.telegram("getWebhookInfo", token=token)
    print(f"ok  webhook: {hook.get('url') or 'none'}")
    if hook.get("last_error_message"):
        print(f"!!  last webhook error: {hook['last_error_message']}")


def cmd_backup(args):
    values = load(args.app)
    store = vault.vault_from_env({**values, "STORE_BACKEND": ""})
    data = {name: store.get(name) for name in store.names()}
    handle = os.open(args.out, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(handle, "w", encoding="utf-8") as out:
        json.dump(data, out, indent=2, ensure_ascii=False)
    print(f"wrote {len(data)} section(s) to {args.out} (UNENCRYPTED, keep it private)")


def main(argv=None):
    parser = argparse.ArgumentParser(prog="zerobill.py", description=__doc__)
    sub = parser.add_subparsers(required=True, dest="cmd")

    def command(name, func, help_text):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("app")
        p.set_defaults(func=func)
        return p

    init = command("init", cmd_init, "connect a Telegram bot and channel, generate keys")
    init.add_argument("--no-store", action="store_true", help="bot/alerts only, no storage channel")
    init.add_argument("--no-alerts", action="store_true", help="storage only, no private alerts")
    command("names", cmd_names, "list configured variable names (not values)")
    command("set", cmd_set, "add your own secret").add_argument("name")
    command("password", cmd_password, "set the app login password")
    command("push", cmd_push, "copy variables to Vercel production").add_argument("--dir", default=".")
    command("webhook", cmd_webhook, "point the bot at your deployed app").add_argument("url")
    run = command("run", cmd_run, "run a local command with the variables loaded")
    run.add_argument("--local", action="store_true", help="store data on disk instead of Telegram")
    command("doctor", cmd_doctor, "check that everything is wired up")
    command("backup", cmd_backup, "export all data to a JSON file").add_argument("out")
    argv = list(sys.argv[1:] if argv is None else argv)
    # Everything after "--" belongs to the command being run, not to us.
    command_line = []
    if "--" in argv:
        split = argv.index("--")
        argv, command_line = argv[:split], argv[split + 1:]
    args = parser.parse_args(argv)
    args.command = command_line
    try:
        args.func(args)
    except (RuntimeError, ValueError) as error:
        die(error)


if __name__ == "__main__":
    main()
