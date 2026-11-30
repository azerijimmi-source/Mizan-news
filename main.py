
import os
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import hashlib
import re
import html
from collections import Counter
from pathlib import Path
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

BAKU = timezone(timedelta(hours=4))
NOW = datetime.now(BAKU)
LATEST_END = NOW.replace(minute=0, second=0, microsecond=0)

STATE = Path("sent_news.json")
CHECKPOINT = "_last_completed_hour"

try:
    old = json.loads(STATE.read_text(encoding="utf-8"))
except FileNotFoundError:
    old = {}

if isinstance(old, list):
    old = {key: NOW.isoformat() for key in old}

last = old.pop(CHECKPOINT, None)

sent = {}
for key, value in old.items():
    try:
        if datetime.fromisoformat(value) >= NOW - timedelta(days=7):
            sent[key] = value
    except (ValueError, TypeError):
        continue

START = (
    datetime.fromisoformat(last).astimezone(BAKU)
    if last else LATEST_END - timedelta(hours=1)
)

END = min(LATEST_END, START + timedelta(hours=24))

SOURCES = {
    "🇦🇿 Azərbaycan": [
        ("Dövlət qərarları", "Azərbaycan prezident sərəncam fərman"),
        ("İqtisadiyyat", "Azərbaycan iqtisadiyyat bank manat"),
        ("Tikinti", "Azərbaycan tikinti tender investisiya"),
        ("Qarabağ", "Qarabağ bərpa tikinti"),
        ("Təhlükəsizlik", "Azərbaycan müdafiə təhlükəsizlik"),
        ("Enerji", "Azərbaycan neft qaz"),
        ("Rəsmi xəbərlər", "site:president.az OR site:cabmin.gov.az"),
        ("Maliyyə", "site:cbar.az OR site:economy.gov.az")
    ],
    "🌍 Dünya": [
        ("Geosiyasət", "geopolitics diplomacy security"),
        ("Enerji", "oil gas energy"),
        ("İqtisadiyyat", "global economy central bank"),
        ("Təhlükəsizlik", "ceasefire sanctions conflict"),
        ("Beynəlxalq xəbərlər", "site:reuters.com OR site:apnews.com"),
        ("Beynəlxalq iqtisadiyyat", "site:imf.org OR site:worldbank.org")
    ]
}

TRUSTED = {
    "president.az", "cabmin.gov.az",
    "cbar.az", "economy.gov.az",
    "mod.gov.az", "azertag.az",
    "apa.az", "report.az", "trend.az",
    "reuters.com", "apnews.com",
    "bbc.com", "bbc.co.uk",
    "un.org", "imf.org", "worldbank.org",
    "ec.europa.eu", "opec.org", "iea.org",
    "stat.gov.az", "taxes.gov.az",
    "socar.az", "minenergy.gov.az",
    "prokurorluq.gov.az", "meclis.gov.az"
}

KEYWORDS = [
    "prezident", "sərəncam", "fərman",
    "nazir", "təyinat", "qanun", "qərar",
    "istintaq", "bank", "manat", "neft",
    "qaz", "tender", "tikinti", "investisiya",
    "qarabağ", "zəngəzur", "təhlükəsizlik",
    "müqavilə", "büdcə", "müdafiə",
    "inflyasiya", "faiz", "mərkəzi bank",
    "sanksiya", "atəşkəs", "ixrac", "idxal",
    "sanction", "ceasefire", "minister",
    "president", "central bank", "oil",
    "gas", "investment", "security",
    "agreement", "economy", "inflation",
    "interest rate", "government",
    "defence", "defense", "diplomacy",
    "trade", "tariff", "currency"
]

stats = Counter()
candidates = []

def save_state(checkpoint):
    data = dict(sent)
    data[CHECKPOINT] = checkpoint
    temp = STATE.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False, indent=2),
        encoding="utf-8"
    )
    temp.replace(STATE)

def trusted(url):
    host = urllib.parse.urlparse(url).hostname or ""
    return any(
        host == domain or host.endswith("." + domain)
        for domain in TRUSTED
    )

def news_hash(value):
    return hashlib.sha256(value.encode("utf-8")).hexdigest()

def send(message, link):
    url = f"https://api.telegram.org/bot{TOKEN}/sendMessage"

    data = json.dumps({
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "link_preview_options": {"is_disabled": True},
        "reply_markup": {
            "inline_keyboard": [[{
                "text": "📰 Xəbəri oxu",
                "url": link
            }]]
        }
    }).encode("utf-8")

    request = urllib.request.Request(
        url,
        data=data,
        headers={"Content-Type": "application/json"}
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            result = json.load(response)
    except Exception as error:
        raise RuntimeError(
            f"Telegram delivery error: {type(error).__name__}"
        ) from None

    if not result.get("ok"):
        raise RuntimeError("Telegram delivery failed")

def get_news(query, region):
    language = "az" if region == "AZ" else "en"

    days = max(1, (NOW - START).days + 1)

    params = urllib.parse.urlencode({
        "q": query + f" when:{days}d",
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

print("MIZAN NEWS 3.1")
print(f"Actual start: {NOW}")
print(f"Monitoring: {START} - {END}")

if START >= END:
    print("No pending completed hours.")
    raise SystemExit(0)

for section, sources in SOURCES.items():

    region = "AZ" if section.startswith("🇦🇿") else "US"

    for category, query in sources:

        stats["queries"] += 1

        try:
            items = get_news(query, region)
            stats["successful_queries"] += 1
        except Exception as error:
            stats["source_errors"] += 1
            print(category, type(error).__name__)
            continue

        stats["received"] += len(items)
        print(f"{section} | {category}: {len(items)} items")

        for item in items:

            title = item.findtext("title", "").strip()
            link = item.findtext("link", "").strip()
            source_node = item.find("source")

            try:
                published = parsedate_to_datetime(
                    item.findtext("pubDate", "")
                )
                if published.tzinfo is None:
                    raise ValueError("Missing timezone")
                published = published.astimezone(BAKU)
            except Exception:
                stats["invalid_date"] += 1
                continue

            if not START <= published < END:
                stats["outside_interval"] += 1
                continue

            stats["inside_interval"] += 1

            if source_node is None:
                stats["untrusted"] += 1
                continue

            source = source_node.text or ""
            source_url = source_node.get("url", "")

            if not trusted(source_url):
                stats["untrusted"] += 1
                continue

            if not title or not link.startswith("https://"):
                stats["invalid_item"] += 1
                continue

            if title.endswith(" - " + source):
                title = title[:-(len(source) + 3)]

            score = sum(
                word in title.lower()
                for word in KEYWORDS
            )

            if score == 0:
                stats["irrelevant"] += 1
                continue

            normalized = re.sub(
                r"\W+", " ", title.lower()
            ).strip()

            title_id = news_hash(normalized)
            link_id = news_hash(link)

            if title_id in sent or link_id in sent:
                stats["duplicates"] += 1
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

stats["candidates"] = len(candidates)

candidates.sort(
    key=lambda x: (x["score"], x["published"]),
    reverse=True
)

try:
    for item in candidates:

        if item["title_id"] in sent or item["link_id"] in sent:
            stats["duplicates"] += 1
            continue

        title = html.escape(item["title"])
        source = html.escape(item["source"])
        published = item["published"]

        message = (
            "🔵 <b>MİZAN NEWS 3.1</b>\n\n"
            f"{item['section']}\n"
            f"📌 {item['category']}\n\n"
            f"<b>{title}</b>\n\n"
            f"🕒 {published:%d.%m.%Y %H:%M} Bakı vaxtı\n"
            f"📰 {source}\n\n"
            "Status: RSS mənbəsində dərc edilib. "
            "Müstəqil təsdiqlənməyib."
        )

        send(message, item["link"])

        sent[item["title_id"]] = NOW.isoformat()
        sent[item["link_id"]] = NOW.isoformat()

        save_state(START.isoformat())
        stats["delivered"] += 1

except Exception:
    stats["delivery_errors"] += 1
    raise

finally:
    print("\n===== MIZAN NEWS DIAGNOSTICS =====")

    labels = {
        "queries": "Total queries",
        "successful_queries": "Successful queries",
        "received": "Received items",
        "inside_interval": "Inside time interval",
        "outside_interval": "Outside time interval",
        "invalid_date": "Invalid publication date",
        "untrusted": "Rejected source",
        "invalid_item": "Invalid news item",
        "irrelevant": "Keyword filter rejection",
        "duplicates": "Duplicate news",
        "candidates": "Selected candidates",
        "delivered": "Delivered to Telegram",
        "source_errors": "Source errors",
        "delivery_errors": "Delivery errors"
    }

    for key, label in labels.items():
        print(f"{label}: {stats[key]}")

    print("==================================")

if stats["source_errors"]:
    save_state(START.isoformat())
    raise RuntimeError("Incomplete source coverage")

save_state(END.isoformat())

print(f"Checkpoint saved: {END}")
print("Mizan News 3.1 monitoring completed.")
