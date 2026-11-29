
import os
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import hashlib
import re
from pathlib import Path
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

BAKU = timezone(timedelta(hours=4))
NOW = datetime.now(BAKU)
END = NOW.replace(minute=0, second=0, microsecond=0)
START = END - timedelta(hours=24)

STATE = Path("sent_news.json")

sent = set(json.loads(STATE.read_text())) if STATE.exists() else set()

SOURCES = {
    "🇦🇿 Azərbaycan": [
        ("Azərbaycan xəbərləri", "Azərbaycan"),
        ("İqtisadiyyat", "Azərbaycan iqtisadiyyat bank manat"),
        ("Tikinti", "Azərbaycan tikinti tender investisiya"),
        ("Qarabağ", "Qarabağ bərpa tikinti"),
    ],
    "🌍 Dünya": [
        ("Dünya", "geopolitics security Reuters"),
        ("Enerji", "oil gas energy Reuters"),
        ("İqtisadiyyat", "global economy central bank Reuters"),
    ]
}

KEYWORDS = [
    "prezident", "sərəncam", "fərman",
    "nazir", "təyinat", "qanun",
    "qərar", "istintaq", "bank",
    "manat", "neft", "qaz", "tender",
    "tikinti", "investisiya", "qarabağ",
    "zəngəzur", "təhlükəsizlik",
    "sanction", "ceasefire", "minister",
    "president", "central bank",
    "oil", "gas", "investment",
    "security", "agreement", "economy"
]

def send(message):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"
    data = json.dumps({
        "chat_id": CHAT_ID,
        "text": message,
        "link_preview_options": {"is_disabled": True}
    }).encode("utf-8")

    request = urllib.request.Request(
        url, data=data,
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)
        if not result.get("ok"):
            raise RuntimeError("Telegram delivery failed")

def get_news(query, region):
    params = urllib.parse.urlencode({
        "q": query + " when:1d",
        "hl": "az" if region == "AZ" else "en",
        "gl": region,
        "ceid": region + (":az" if region == "AZ" else ":en")
    })

    url = "https://news.google.com/rss/search?" + params
    request = urllib.request.Request(
        url, headers={"User-Agent": "Mozilla/5.0"}
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        root = ET.fromstring(response.read())

    return root.findall("./channel/item")

for section, sources in SOURCES.items():
    region = "AZ" if section.startswith("🇦🇿") else "US"

    for category, query in sources:
        try:
            items = get_news(query, region)
        except Exception as error:
            print(category, type(error).__name__)
            continue

        for item in items:
            title = item.findtext("title", "")
            link = item.findtext("link", "")
            source = item.findtext("source", "")

            try:
                published = parsedate_to_datetime(
                    item.findtext("pubDate", "")
                ).astimezone(BAKU)
            except Exception:
                continue

            if not START <= published < END:
                continue

            if not any(k in title.lower() for k in KEYWORDS):
                continue

            normalized = re.sub(r"\W+", " ", title.lower())
            news_id = hashlib.sha256(
                normalized.encode("utf-8")
            ).hexdigest()

            if news_id in sent or not link:
                continue

            message = (
                f"🔵 MİZAN NEWS 2.1\n\n"
                f"{section}\n"
                f"📌 {category}\n\n"
                f"{title}\n\n"
                f"🕒 {published:%d.%m.%Y %H:%M} Bakı vaxtı\n"
                f"📰 {source}\n"
                f"Status: İlkin xəbər, müstəqil təsdiqlənməyib.\n\n"
                f"Mənbəyə keçid:\n{link}"
            )

            send(message)
            sent.add(news_id)
            STATE.write_text(json.dumps(sorted(sent)))

print("News monitoring completed.")
