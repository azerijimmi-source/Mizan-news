import os
import json
import urllib.request

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

message = (
    "🟢 MİZAN NEWS 2.0\n\n"
    "Telegram bağlantısı uğurla quruldu.\n"
    "Xəbər sisteminin ilkin testi."
)

url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

data = json.dumps({
    "chat_id": CHAT_ID,
    "text": message
}).encode("utf-8")

request = urllib.request.Request(
    url,
    data=data,
    headers={"Content-Type": "application/json"}
)

with urllib.request.urlopen(request) as response:
    result = json.load(response)
    if not result.get("ok"):
        raise RuntimeError("Telegram error")

print("Test successful")
