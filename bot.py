
import os
import time
import requests
import threading
import hashlib
import hmac

from flask import Flask, request, abort

app = Flask(__name__)

TG_TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
MONO_TOKEN = os.getenv("MONO_TOKEN", "")
CHAT_ID = os.getenv("TELEGRAM_CHAT_ID", "")
URL = os.environ["RENDER_EXTERNAL_URL"]

TG = f"https://api.telegram.org/bot{TG_TOKEN}"
MONO = "https://api.monobank.ua"

SECRET = hashlib.sha256(TG_TOKEN.encode()).hexdigest()

sent = set()
started = int(time.time())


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
            "text": str(chat)
        }

    if str(chat) == CHAT_ID and text == "/test":
        return {
            "method": "sendMessage",
            "chat_id": chat,
            "text": "ТЕСТ: +300,00 грн"
        }

    return "OK"


def get_account():
    r = requests.get(
        MONO + "/personal/client-info",
        headers={"X-Token": MONO_TOKEN},
        timeout=20
    )

    print("MONO CLIENT STATUS:", r.status_code, flush=True)
    r.raise_for_status()

    data = r.json()
    accounts = list(data.get("accounts", []))

    for client in data.get("managedClients", []):
        accounts.extend(client.get("accounts", []))

    eligible = {
        a["id"] for a in accounts
        if a.get("type") == "fop"
        and a.get("currencyCode") == 980
    }

    if len(eligible) == 1:
        return next(iter(eligible))

    return None


def monitor():
    if not MONO_TOKEN or not CHAT_ID:
        print("CONFIGURATION REQUIRED", flush=True)
        return

    try:
        account = get_account()
    except Exception:
        print("MONO CONNECTION ERROR", flush=True)
        return

    if not account:
        print("ONE FOP ACCOUNT REQUIRED", flush=True)
        return

    print("MONO ACCOUNT CONNECTED", flush=True)

    while True:
        try:
            now = int(time.time())
            since = max(started, now - 86400)

            r = requests.get(
                f"{MONO}/personal/statement/"
                f"{account}/{since}/{now}",
                headers={"X-Token": MONO_TOKEN},
                timeout=20
            )

            print("MONO API STATUS:", r.status_code, flush=True)
            r.raise_for_status()

            for item in reversed(r.json()):
                amount = item.get("amount", 0)
                tid = item.get("id")

                if not tid or tid in sent:
                    continue

                if amount <= 0 or item.get("hold", False):
                    continue

                text = f"+{amount // 100},{amount % 100:02d} грн"

                response = requests.post(
                    TG + "/sendMessage",
                    json={
                        "chat_id": CHAT_ID,
                        "text": text
                    },
                    timeout=15
                )

                if response.ok and response.json().get("ok"):
                    sent.add(tid)
                    print("NOTIFICATION SENT", flush=True)

        except Exception:
            print("MONITOR ERROR", flush=True)

        time.sleep(65)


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
    print("TELEGRAM CONNECTION ERROR", flush=True)


threading.Thread(
    target=monitor,
    daemon=True
).start()
