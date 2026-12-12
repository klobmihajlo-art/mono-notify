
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
