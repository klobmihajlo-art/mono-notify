
import os
import time
import hmac
import hashlib
import sqlite3
import threading
import requests

from flask import Flask, request, abort

app = Flask(__name__)

TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
MONO_TOKEN = os.getenv("MONO_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
IBAN = os.getenv("MONO_FOP_IBAN", "").replace(" ", "")
URL = os.environ["RENDER_EXTERNAL_URL"]

DB_PATH = os.getenv("DB_PATH", "/tmp/payments.db")

TG = f"https://api.telegram.org/bot{TG_TOKEN}"
MONO = "https://api.monobank.ua"

SECRET = hashlib.sha256(TG_TOKEN.encode()).hexdigest()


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

    data = request.get_json(silent=True) or {}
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


def get_fop_account():
    response = requests.get(
        MONO + "/personal/client-info",
        headers={"X-Token": MONO_TOKEN},
        timeout=20
    )

    print("MONO CLIENT STATUS:", response.status_code, flush=True)
    response.raise_for_status()

    data = response.json()
    accounts = list(data.get("accounts", []))

    for client in data.get("managedClients", []):
        accounts.extend(client.get("accounts", []))

    for account in accounts:
        if (
            account.get("type") == "fop"
            and account.get("iban") == IBAN
            and account.get("currencyCode") == 980
        ):
            return account["id"]

    return None


def send_message(amount):
    text = f"+{amount // 100},{amount % 100:02d} грн"

    response = requests.post(
        TG + "/sendMessage",
        json={
            "chat_id": CHAT_ID,
            "text": text
        },
        timeout=15
    )

    return response.ok and response.json().get("ok")


def monitor():
    if not MONO_TOKEN or not CHAT_ID or not IBAN:
        print("CONFIGURATION REQUIRED", flush=True)
        return

    account_id = None

    while not account_id:
        try:
            account_id = get_fop_account()

            if not account_id:
                print("FOP ACCOUNT NOT FOUND", flush=True)
                return

        except Exception:
            print("MONO CONNECTION ERROR", flush=True)
            time.sleep(65)

    print("FOP ACCOUNT CONNECTED", flush=True)

    db = sqlite3.connect(DB_PATH)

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

    time.sleep(65)

    while True:
        try:
            now = int(time.time())
            since = max(started, now - 86400)

            response = requests.get(
                f"{MONO}/personal/statement/"
                f"{account_id}/{since}/{now}",
                headers={"X-Token": MONO_TOKEN},
                timeout=20
            )

            print(
                "MONO API STATUS:",
                response.status_code,
                flush=True
            )

            response.raise_for_status()

            items = sorted(
                response.json(),
                key=lambda x: x.get("time", 0)
            )

            for item in items:
                amount = item.get("amount", 0)
                transaction_id = item.get("id")

                if not transaction_id:
                    continue

                if amount <= 0:
                    continue

                if item.get("hold", False):
                    continue

                exists = db.execute(
                    "SELECT id FROM sent WHERE id = ?",
                    (transaction_id,)
                ).fetchone()

                if exists:
                    continue

                if send_message(amount):
                    db.execute(
                        "INSERT INTO sent VALUES (?)",
                        (transaction_id,)
                    )
                    db.commit()

                    print("NOTIFICATION SENT", flush=True)

                else:
                    print("TELEGRAM SEND ERROR", flush=True)

        except Exception:
            print("MONITOR ERROR", flush=True)

        time.sleep(65)


try:
    response = requests.post(
        TG + "/setWebhook",
        json={
            "url": URL + "/webhook",
            "secret_token": SECRET
        },
        timeout=15
    )

    print("TELEGRAM STATUS:", response.status_code, flush=True)

except requests.RequestException:
    print("TELEGRAM WEBHOOK ERROR", flush=True)


threading.Thread(
    target=monitor,
    daemon=True
).start()
