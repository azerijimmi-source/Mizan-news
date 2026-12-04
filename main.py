
import os
import json
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET
import hashlib
import re
import html
import time
from pathlib import Path
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime

TOKEN = os.environ["TELEGRAM_BOT_TOKEN"]
CHAT_ID = os.environ["TELEGRAM_CHAT_ID"]

BAKU = timezone(timedelta(hours=4))
NOW = datetime.now(BAKU)
END = NOW.replace(minute=0, second=0, microsecond=0)
START = END - timedelta(hours=24)

STATE = Path("sent_news.json")
CACHE = Path("translation_cache.json")

def load_json(path, default):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (FileNotFoundError, ValueError):
        return default

sent = load_json(STATE, {})
translations = load_json(CACHE, {})

if isinstance(sent, list):
    sent = {key: NOW.isoformat() for key in sent}

if not isinstance(sent, dict):
    sent = {}

if not isinstance(translations, dict):
    translations = {}

if not sent:
    START = END - timedelta(hours=1)

def save_json(path, data):
    temp = path.with_suffix(".tmp")
    temp.write_text(
        json.dumps(data, ensure_ascii=False),
        encoding="utf-8"
    )
    temp.replace(path)

def digest(value):
    return hashlib.sha256(
        value.encode("utf-8")
    ).hexdigest()

GROUPS = [
    ("🇦🇿 Azərbaycan", "az", "AZ", """
        president.az cabmin.gov.az cbar.az
        economy.gov.az mod.gov.az azertag.az
        apa.az report.az trend.az
        stat.gov.az taxes.gov.az minenergy.gov.az
    """),
    ("🇺🇸 ABŞ", "en", "US", """
        apnews.com bloomberg.com cnn.com
        cnbc.com nytimes.com wsj.com
        washingtonpost.com
    """),
    ("🇬🇧 Böyük Britaniya", "en", "GB", """
        reuters.com bbc.com bbc.co.uk
        ft.com theguardian.com sky.com
    """),
    ("🇫🇷 Fransa", "fr", "FR", """
        afp.com france24.com lemonde.fr rfi.fr
    """),
    ("🇩🇪 Almaniya", "de", "DE", """
        dpa.com dw.com spiegel.de tagesschau.de
    """),
    ("🇹🇷 Türkiyə", "tr", "TR", """
        aa.com.tr trthaber.com dha.com.tr ntv.com.tr
    """),
    ("🇷🇺 Rusiya", "ru", "RU", """
        tass.ru interfax.ru rbc.ru
        ria.ru kommersant.ru
    """),
    ("🇨🇳 Çin", "en", "US", """
        news.cn xinhuanet.com cgtn.com scmp.com
    """),
    ("🇮🇷 İran", "en", "US", """
        irna.ir isna.ir tasnimnews.com
        mehrnews.com presstv.ir
    """),
    ("🌍 Yaxın Şərq", "en", "US", """
        aljazeera.com alarabiya.net
        qna.org.qa spa.gov.sa wam.ae
        thenationalnews.com
        timesofisrael.com haaretz.com
    """),
    ("🌏 Asiya", "en", "US", """
        kyodonews.net nhk.or.jp
        asia.nikkei.com yna.co.kr
        aninews.in thehindu.com ptinews.com
    """),
    ("🇪🇺 Avropa", "en", "GB", """
        euronews.com politico.eu
        ansa.it efe.com elpais.com
    """),
    ("🌐 Beynəlxalq təşkilatlar", "en", "US", """
        un.org imf.org worldbank.org
        ec.europa.eu opec.org iea.org nato.int
    """)
]

TOPICS = {
    "Dövlət və siyasət": """
        prezident sərəncam fərman nazir
        təyinat qanun qərar parlament
        president minister government
        parliament election decree
        президент правительство министр
        указ закон seçim hükümet bakan
        gouvernement ministre président
        regierung minister gesetz
    """,
    "İqtisadiyyat və maliyyə": """
        iqtisadiyyat bank manat büdcə
        inflyasiya valyuta investisiya
        economy inflation bank currency
        investment tariff budget rates
        экономика банк рубль инфляция
        инвестиции бюджет faiz ekonomi
        yatırım économie banque
        wirtschaft inflation
    """,
    "Enerji": """
        neft qaz enerji socar
        oil gas energy opec lng
        нефть газ энергетика
        petrol doğalgaz enerji
        pétrole énergie gaz öl energie
    """,
    "Tikinti və infrastruktur": """
        tikinti tender infrastruktur
        qarabağ bərpa zəngəzur
        construction infrastructure
        railway airport highway
        строительство инфраструктура
        inşaat ihale altyapı
        bâtiment infrastruktur bau
    """,
    "Geosiyasət və təhlükəsizlik": """
        təhlükəsizlik müdafiə istintaq
        müharibə sülh müqavilə
        security defence defense
        ceasefire sanctions conflict
        military diplomacy agreement
        санкции безопасность война
        перемирие оборона
        güvenlik savunma ateşkes
        sécurité défense sanctions
        sicherheit verteidigung
    """
}

TOPICS = {
    key: value.split()
    for key, value in TOPICS.items()
}

STATE_LINKED = set("""
    president.az cabmin.gov.az cbar.az
    economy.gov.az mod.gov.az azertag.az
    stat.gov.az taxes.gov.az minenergy.gov.az
    tass.ru ria.ru news.cn xinhuanet.com
    cgtn.com irna.ir presstv.ir
    aa.com.tr trthaber.com
    qna.org.qa spa.gov.sa wam.ae
""".split())

def classify(title):
    text = title.casefold()

    scores = {
        category: sum(
            bool(re.search(
                r"(?<!\w)" + re.escape(word.casefold()),
                text
            ))
            for word in words
        )
        for category, words in TOPICS.items()
    }

    category = max(scores, key=scores.get)
    return category, scores[category]

def translate_az(text):
    key = digest("az:" + text)

    if key in translations:
        return translations[key], True

    params = urllib.parse.urlencode({
        "client": "gtx",
        "sl": "auto",
        "tl": "az",
        "dt": "t",
        "q": text
    })

    url = (
        "https://translate.googleapis.com/"
        "translate_a/single?" + params
    )

    try:
        request = urllib.request.Request(
            url,
            headers={"User-Agent": "Mozilla/5.0"}
        )

        with urllib.request.urlopen(
            request, timeout=10
        ) as response:
            result = json.load(response)

        translated = "".join(
            part[0]
            for part in result[0]
            if part and part[0]
        ).strip()

        if translated:
            translations[key] = translated
            save_json(CACHE, translations)
            return translated, True

    except Exception as error:
        print("Translation error:", type(error).__name__)

    return text, False

def fetch_source(task):
    region, language, country, domain = task

    params = urllib.parse.urlencode({
        "q": f"site:{domain} when:2d",
        "hl": language,
        "gl": country,
        "ceid": f"{country}:{language}"
    })

    url = "https://news.google.com/rss/search?" + params

    request = urllib.request.Request(
        url,
        headers={"User-Agent": "Mozilla/5.0"}
    )

    try:
        with urllib.request.urlopen(
            request, timeout=15
        ) as response:
            root = ET.fromstring(response.read())

        items = root.findall("./channel/item")
        result = []

        for item in items:
            title = item.findtext("title", "").strip()
            link = item.findtext("link", "").strip()
            node = item.find("source")

            if node is None:
                continue

            source = (node.text or domain).strip()

            host = (
                urllib.parse.urlparse(
                    node.get("url", "")
                ).hostname or ""
            ).lower()

            if not (
                host == domain
                or host.endswith("." + domain)
            ):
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

            if not title or not link.startswith("https://"):
                continue

            suffix = " - " + source

            if title.endswith(suffix):
                title = title[:-len(suffix)]

            category, score = classify(title)

            if score == 0:
                continue

            normalized = re.sub(
                r"\W+", " ", title.casefold()
            ).strip()

            title_id = digest(normalized)
            link_id = digest(link)

            if title_id in sent or link_id in sent:
                continue

            result.append({
                "region": region,
                "language": language,
                "domain": domain,
                "source": source,
                "title": title,
                "link": link,
                "published": published,
                "category": category,
                "score": score,
                "title_id": title_id,
                "link_id": link_id
            })

        print(
            f"{domain}: RSS={len(items)}, "
            f"candidates={len(result)}"
        )

        return result, 0

    except Exception as error:
        print(f"{domain}: {type(error).__name__}")
        return [], 1

def send(item):
    original = item["title"]

    if item["language"] == "az":
        translated = original
        translation_status = ""
    else:
        translated, success = translate_az(original)

        translation_status = (
            "🌐 Azərbaycan dilinə avtomatik tərcümə."
            if success else
            "⚠️ Tərcümə alınmadı. Orijinal başlıq."
        )

    title = html.escape(translated)
    source = html.escape(item["source"])
    region = html.escape(item["region"])
    category = html.escape(item["category"])
    published = item["published"]

    section = (
        "🇦🇿 Azərbaycan"
        if item["region"].startswith("🇦🇿")
        else "🌍 Dünya"
    )

    status = (
        "Rəsmi və ya dövlətə bağlı mənbənin məlumatı."
        if item["domain"] in STATE_LINKED
        else "Mənbənin dərc etdiyi məlumat."
    )

    message = (
        "🔵 <b>MİZAN NEWS 4.1</b>\n\n"
        f"{section}\n"
        f"📍 {region}\n"
        f"📌 {category}\n\n"
        f"<b>{title}</b>\n\n"
    )

    if translated != original:
        message += (
            f"<i>Orijinal: "
            f"{html.escape(original)}</i>\n\n"
        )

    message += (
        f"🕒 {published:%d.%m.%Y %H:%M} Bakı vaxtı\n"
        f"📰 {source}\n\n"
        f"Status: {status}\n"
        "Müstəqil təsdiq aparılmayıb.\n"
        "Vaxt: RSS məlumatına əsasən."
    )

    if translation_status:
        message += "\n" + translation_status

    if published < END - timedelta(hours=1):
        message += "\n⏳ Gecikmiş xəbər monitorinqi."

    data = json.dumps({
        "chat_id": CHAT_ID,
        "text": message,
        "parse_mode": "HTML",
        "link_preview_options": {
            "is_disabled": True
        },
        "reply_markup": {
            "inline_keyboard": [[{
                "text": "📰 Mənbədə oxu",
                "url": item["link"]
            }]]
        }
    }).encode("utf-8")

    request = urllib.request.Request(
        f"https://api.telegram.org/bot{TOKEN}/sendMessage",
        data=data,
        headers={"Content-Type": "application/json"}
    )

    with urllib.request.urlopen(
        request, timeout=30
    ) as response:
        result = json.load(response)

    if not result.get("ok"):
        raise RuntimeError("Telegram delivery failed")

tasks = [
    (region, language, country, domain)
    for region, language, country, domains in GROUPS
    for domain in domains.split()
]

print(f"Monitoring: {START} - {END}")
print(f"Sources: {len(tasks)}")

candidates = []
errors = 0

with ThreadPoolExecutor(max_workers=6) as executor:
    for items, error in executor.map(fetch_source, tasks):
        candidates.extend(items)
        errors += error

candidates.sort(
    key=lambda item: (
        item["published"] >= END - timedelta(hours=1),
        item["score"],
        item["published"]
    ),
    reverse=True
)

delivered = 0
source_counts = Counter()

for item in candidates:

    if item["title_id"] in sent:
        continue

    if item["link_id"] in sent:
        continue

    if source_counts[item["domain"]] >= 3:
        continue

    if delivered >= 30:
        break

    send(item)

    sent[item["title_id"]] = NOW.isoformat()
    sent[item["link_id"]] = NOW.isoformat()

    save_json(STATE, sent)

    delivered += 1
    source_counts[item["domain"]] += 1

    time.sleep(1.2)

save_json(STATE, sent)
save_json(CACHE, translations)

print(f"Candidates: {len(candidates)}")
print(f"Delivered: {delivered}")
print(f"Source errors: {errors}")
print(f"Delivery by source: {dict(source_counts)}")
print(f"Translation cache: {len(translations)}")

if errors == len(tasks):
    raise RuntimeError("All news queries failed")

print("Mizan News 4.1 monitoring completed.")
