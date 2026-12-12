
import os
import hashlib
import hmac
import requests
from flask import Flask, request, abort

app = Flask(__name__)

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
URL = os.environ["RENDER_EXTERNAL_URL"]
SECRET = hashlib.sha256(TOKEN.encode()).hexdigest()

@app.route("/")
def home():
    return "MONO Notify - DEMO ONLINE"

@app.route("/webhook", methods=["POST"])
def webhook():
    header = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not hmac.compare_digest(header, SECRET):
        abort(403)

    data = request.get_json() or {}
    message = data.get("message", {})
    chat_id = message.get("chat", {}).get("id")
    text = message.get("text", "")

    if chat_id and text in ("/start", "/test"):
        return {
            "method": "sendMessage",
            "chat_id": chat_id,
            "text": "🧪 ТЕСТ\n+300,00 грн"
        }

    return "OK"

try:
    response = requests.post(
        f"https://api.telegram.org/bot{TOKEN}/setWebhook",
        json={
            "url": URL + "/webhook",
            "secret_token": SECRET
        },
        timeout=15
    )
    print("Webhook status:", response.status_code)
except requests.RequestException:
    print("Webhook setup failed")

import time

MONO_TOKEN = os.environ.get("MONO_TOKEN")

if MONO_TOKEN:
    try:
        response = requests.get(
            "https://api.monobank.ua/api/merchant/statement",
            headers={"X-Token": MONO_TOKEN},
            params={"from": int(time.time()) - 3600},
            timeout=10
        )
        print("MONO API STATUS:", response.status_code)
    except requests.RequestException:
        print("MONO API CONNECTION ERROR")
else:
    print("MONO TOKEN NOT CONFIGURED")

import os
import time
import hmac
import hashlib
import sqlite3
import threading
import requests

from flask import Flask, request, abort

app = Flask(__name__)

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
MONO = os.getenv("MONO_TOKEN")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID")
URL = os.environ["RENDER_EXTERNAL_URL"]

DB = os.getenv("DB_PATH", "/tmp/payments.db")
SECRET = hashlib.sha256(TOKEN.encode()).hexdigest()

TG = f"https://api.telegram.org/bot{TOKEN}"


@app.route("/")
def home():
    return "MONO Notify ONLINE"


@app.route("/webhook", methods=["POST"])
def webhook():
    secret = request.headers.get(
        "X-Telegram-Bot-Api-Secret-Token", ""
    )

    if not hmac.compare_digest(secret, SECRET):
        abort(403)

    data = request.get_json() or {}
    msg = data.get("message", {})
    chat = msg.get("chat", {}).get("id")
    text = msg.get("text", "").split("@")[0]

    if chat and text == "/id":
        return {
            "method": "sendMessage",
            "chat_id": chat,
            "text": f"Chat ID: {chat}"
        }

    if chat and str(chat) == CHAT_ID and text == "/test":
        return {
            "method": "sendMessage",
            "chat_id": chat,
            "text": "ТЕСТ: +300,00 грн"
        }

    return "OK"


def monitor():
    if not MONO or not CHAT_ID:
        print("MONO CONFIGURATION REQUIRED", flush=True)
        return

    db = sqlite3.connect(DB)

    db.execute("""
        CREATE TABLE IF NOT EXISTS sent (
            id TEXT PRIMARY KEY
        )
    """)

    db.execute("""
        CREATE TABLE IF NOT EXISTS config (
            started INTEGER
        )
    """)

    row = db.execute(
        "SELECT started FROM config LIMIT 1"
    ).fetchone()

    if row:
        started = row[0]
    else:
        started = int(time.time())
        db.execute(
            "INSERT INTO config VALUES (?)",
            (started,)
        )

    db.commit()

    while True:
        try:
            now = int(time.time())

            r = requests.get(
                "https://api.monobank.ua/api/merchant/statement",
                headers={"X-Token": MONO},
                params={
                    "from": max(started, now - 86400),
                    "to": now
                },
                timeout=20
            )

            print("MONO API STATUS:", r.status_code, flush=True)
            r.raise_for_status()

            for item in reversed(r.json()["list"]):
                if item.get("status") != "success":
                    continue

                if item.get("ccy") != 980:
                    continue

                if item.get("cancelList"):
                    continue

                payment_id = item["invoiceId"]
                amount = item["amount"]

                if amount <= 0:
                    continue

                exists = db.execute(
                    "SELECT id FROM sent WHERE id = ?",
                    (payment_id,)
                ).fetchone()

                if exists:
                    continue

                message = (
                    f"+{amount // 100},"
                    f"{amount % 100:02d} грн"
                )

                sent = requests.post(
                    TG + "/sendMessage",
                    json={
                        "chat_id": CHAT_ID,
                        "text": message
                    },
                    timeout=15
                )

                if sent.ok and sent.json().get("ok"):
                    db.execute(
                        "INSERT INTO sent VALUES (?)",
                        (payment_id,)
                    )
                    db.commit()
                else:
                    print("TELEGRAM SEND ERROR", flush=True)

        except Exception:
            print("MONITOR REQUEST ERROR", flush=True)

        time.sleep(60)


try:
    requests.post(
        TG + "/setWebhook",
        json={
            "url": URL + "/webhook",
            "secret_token": SECRET
        },
        timeout=15
    )
except requests.RequestException:
    print("WEBHOOK SETUP ERROR", flush=True)


threading.Thread(
    target=monitor,
    daemon=True
).start()
