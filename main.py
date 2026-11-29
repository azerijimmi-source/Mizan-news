
import os
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import hashlib
import re
import html
from pathlib import Path
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

BAKU = timezone(timedelta(hours=4))
NOW = datetime.now(BAKU)
END = NOW.replace(minute=0, second=0, microsecond=0)
START = END - timedelta(hours=1)

STATE = Path("sent_news.json")

try:
    old_state = json.loads(STATE.read_text())
except (FileNotFoundError, ValueError):
    old_state = {}

if isinstance(old_state, list):
    sent = {key: NOW.isoformat() for key in old_state}
else:
    sent = old_state

sent = {
    key: value for key, value in sent.items()
    if datetime.fromisoformat(value) >= NOW - timedelta(days=7)
}

SOURCES = {
    "🇦🇿 Azərbaycan": [
        ("Dövlət qərarları", "Azərbaycan prezident sərəncam"),
        ("İqtisadiyyat", "Azərbaycan iqtisadiyyat bank manat"),
        ("Tikinti", "Azərbaycan tikinti tender investisiya"),
        ("Qarabağ", "Qarabağ bərpa tikinti"),
        ("Təhlükəsizlik", "Azərbaycan təhlükəsizlik müdafiə"),
        ("Enerji", "Azərbaycan neft qaz")
    ],
    "🌍 Dünya": [
        ("Geosiyasət", "geopolitics diplomacy security"),
        ("Enerji", "oil gas energy"),
        ("İqtisadiyyat", "global economy central bank"),
        ("Təhlükəsizlik", "ceasefire sanctions conflict")
    ]
}

TRUSTED_DOMAINS = {
    "president.az", "cabmin.gov.az",
    "cbar.az", "economy.gov.az",
    "mod.gov.az", "azertag.az",
    "apa.az", "report.az",
    "trend.az", "reuters.com",
    "apnews.com", "bbc.com",
    "bbc.co.uk", "un.org",
    "imf.org", "worldbank.org",
    "ec.europa.eu", "opec.org",
    "iea.org"
}

KEYWORDS = [
    "prezident", "sərəncam", "fərman",
    "nazir", "təyinat", "qanun",
    "qərar", "istintaq", "bank",
    "manat", "neft", "qaz", "tender",
    "tikinti", "investisiya", "qarabağ",
    "zəngəzur", "təhlükəsizlik",
    "müqavilə", "büdcə", "müdafiə",
    "sanction", "ceasefire", "minister",
    "president", "central bank",
    "oil", "gas", "investment",
    "security", "agreement", "economy",
    "inflation", "interest rate",
    "government", "defence", "defense"
]

def save_state():
    STATE.write_text(
        json.dumps(sent, ensure_ascii=False),
        encoding="utf-8"
    )

def trusted(url):
    host = urllib.parse.urlparse(url).hostname or ""
    return any(
        host == domain or host.endswith("." + domain)
        for domain in TRUSTED_DOMAINS
    )

def send(message, link):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    data = json.dumps({
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "link_preview_options": {
            "is_disabled": True
        },
        "reply_markup": {
            "inline_keyboard": [[
                {
                    "text": "📰 Mənbədə oxu",
                    "url": link
                }
            ]]
        }
    }).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        result = json.load(response)

    if not result.get("ok"):
        raise RuntimeError("Telegram delivery failed")

def get_news(query, region):
    language = "az" if region == "AZ" else "en"

    params = urllib.parse.urlencode({
        "q": query + " when:1d",
        "hl": language,
        "gl": region,
        "ceid": region + ":" + language
    })

    url = "https://news.google.com/rss/search?" + params

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    with urllib.request.urlopen(request, timeout=25) as response:
        root = ET.fromstring(response.read())

    return root.findall("./channel/item")

def news_hash(value):
    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()

candidates = []
errors = 0
delivered = 0

print(f"Monitoring: {START} - {END}")

for section, sources in SOURCES.items():

    region = "AZ" if section.startswith("🇦🇿") else "US"

    for category, query in sources:

        try:
            items = get_news(query, region)
        except Exception as error:
            errors += 1
            print(category, type(error).__name__)
            continue

        for item in items:

            title = item.findtext("title", "").strip()
            link = item.findtext("link", "").strip()

            source_node = item.find("source")

            if source_node is None:
                continue

            source = source_node.text or ""
            source_url = source_node.get("url", "")

            if not trusted(source_url):
                continue

            try:
                published = parsedate_to_datetime(
                    item.findtext("pubDate", "")
                )

                if published.tzinfo is None:
                    continue

                published = published.astimezone(BAKU)

            except Exception:
                continue

            if not START <= published < END:
                continue

            if not title or not link:
                continue

            if not link.startswith("https://"):
                continue

            if title.endswith(" - " + source):
                title = title[:-(len(source) + 3)]

            score = sum(
                word in title.lower()
                for word in KEYWORDS
            )

            if score == 0:
                continue

            normalized = re.sub(
                r"\W+", " ", title.lower()
            ).strip()

            title_id = news_hash(normalized)
            link_id = news_hash(link)

            if title_id in sent or link_id in sent:
                continue

            candidates.append({
                "section": section,
                "category": category,
                "title": title,
                "link": link,
                "source": source,
                "published": published,
                "score": score,
                "title_id": title_id,
                "link_id": link_id
            })

candidates.sort(
    key=lambda item: (
        item["score"],
        item["published"]
    ),
    reverse=True
)

for item in candidates:

    if item["title_id"] in sent:
        continue

    if item["link_id"] in sent:
        continue

    title = html.escape(item["title"])
    source = html.escape(item["source"])
    published = item["published"]

    message = (
        "🔵 <b>MİZAN NEWS 3.0</b>\n\n"
        f"{item['section']}\n"
        f"📌 {item['category']}\n\n"
        f"<b>{title}</b>\n\n"
        f"🕒 {published:%d.%m.%Y %H:%M} Bakı vaxtı\n"
        f"📰 {source}\n\n"
        "Status: Mənbədə dərc edilib, "
        "müstəqil təsdiqlənməyib."
    )

    send(message, item["link"])

    sent[item["title_id"]] = NOW.isoformat()
    sent[item["link_id"]] = NOW.isoformat()

    save_state()
    delivered += 1

save_state()

print(f"Delivered: {delivered}")
print(f"Source errors: {errors}")

if errors:
    raise RuntimeError("Some news queries failed")

print("Mizan News monitoring completed.")
