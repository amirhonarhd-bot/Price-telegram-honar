import os
import re
import requests
from bs4 import BeautifulSoup

OWN = "honaravval_gift"
SUP = "kadoland_box"
MIN_MARGIN = 0.0  # برای هشدار وقتی سودت زیر ۵٪ شد: 0.05

# هر ردیف: ([شماره پست‌های تو], شماره پست کادولند, اسم)
# شماره پست = عدد آخر لینک
PAIRS = [
    ([974, 975], 7460, "جعبه مربع ۳ سایز"),
    ([976], 7462, "جعبه پاپیون‌دار ۴ عددی"),
    ([977], 7463, "جعبه مستطیل درب‌طلقی ۴ عددی"),
    ([978], 7464, "جعبه درب‌طلقی ۶ عددی"),
    ([985], 7465, "گاری یلدا"),
    ([986], 7466, "درختچه یلدا"),
    ([987], 7467, "شمع هندوانه"),
    ([932], 7433, "جعبه دستبندی پاپیون صلیبی ۱۲ عددی"),
    ([946, 947, 948, 949, 950, 951, 952], 7453, "جعبه ۱۰ سایز هارد روبان طلاکوب"),
    ([934, 935, 936, 937], 7448, "جعبه ۱۰ سایز هارد"),
    ([921, 922], 7438, "رباندار ۴ عددی (ارزان) - تأیید شود"),
    ([923, 924], 7440, "رباندار ۴ عددی (گران) - تأیید شود"),
    ([925], 7442, "رباندار ۶ عددی"),
]

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
HEADERS = {"User-Agent": "Mozilla/5.0"}
CACHE = {}


def norm(t):
    t = t.translate(DIGITS)
    t = t.replace("ي", "ی").replace("ك", "ک").replace("\u200c", "").replace("_", " ")
    return t


def get_prices(t):
    found = re.findall(r"\d{1,3}(?:[/,٬]\d{3})+", t)
    return [int(re.sub(r"[/,٬]", "", f)) for f in found]


def fetch_post(channel, pid):
    key = (channel, pid)
    if key in CACHE:
        return CACHE[key]
    text = ""
    try:
        r = requests.get(
            f"https://t.me/{channel}/{pid}",
            params={"embed": "1", "mode": "tme"},
            timeout=30, headers=HEADERS,
        )
        soup = BeautifulSoup(r.text, "html.parser")
        t = soup.select_one("div.tgme_widget_message_text")
        if t:
            text = t.get_text("\n")
    except Exception:
        pass
    CACHE[key] = text
    return text


def fetch_posts(channel, pages):
    posts = {}
    url = f"https://t.me/s/{channel}"
    for _ in range(pages):
        r = requests.get(url, timeout=30, headers=HEADERS)
        soup = BeautifulSoup(r.text, "html.parser")
        ids = []
        for m in soup.select("div.tgme_widget_message"):
            post = m.get("data-post")
            if not post:
                continue
            pid = int(post.split("/")[1])
            ids.append(pid)
            t = m.select_one("div.tgme_widget_message_text")
            if t:
                posts[pid] = t.get_text("\n")
        if not ids:
            break
        url = f"https://t.me/s/{channel}?before={min(ids)}"
    return posts


def send(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000],
              "disable_web_page_preview": "true"},
        timeout=30,
    )


def send_long(header, items):
    chunk = header
    for it in items:
        if len(chunk) + len(it) > 3500:
            send(chunk)
            chunk = ""
        chunk += "\n\n" + it
    if chunk.strip():
        send(chunk)


def main():
    bad, ok, fail = [], [], []
    used = set()
    for own_ids, sup_id, name in PAIRS:
        sp = get_prices(norm(fetch_post(SUP, sup_id)))
        for oid in own_ids:
            used.add(oid)
            op = get_prices(norm(fetch_post(OWN, oid)))
            link = f"https://t.me/{OWN}/{oid}"
            if not op or not sp:
                fail.append(f"❔ {name}\nقیمت خوانده نشد\n{link}")
                continue
            for i, (a, b) in enumerate(zip(op, sp)):
                label = f" (قیمت {i + 1})" if len(op) > 1 else ""
                line = f"{name}{label}\nقیمت تو: {a:,} | تأمین‌کننده: {b:,}\n{link}"
                if a <= b * (1 + MIN_MARGIN):
                    bad.append("⚠️ " + line)
                else:
                    ok.append("✅ " + line)

    always = os.environ.get("ALWAYS_SEND") == "1"

    if bad:
        send_long("قیمت این محصولات را اصلاح کن:", bad)
    elif always:
        send_long("همه‌ی قیمت‌ها اوکی است:", ok)
    if fail and always:
        send_long("این‌ها خوانده نشدند:", fail)

    if always:
        own = fetch_posts(OWN, 4)
        unmatched = []
        for pid in sorted(own, reverse=True)[:70]:
            if pid not in used and get_prices(norm(own[pid])):
                lines = [l.strip() for l in own[pid].split("\n")
                         if len(re.sub(r"\W", "", l)) > 1]
                title = " | ".join(lines[:3])[:90]
                price = get_prices(norm(own[pid]))[0]
                unmatched.append(f"{title} — {price:,}\nhttps://t.me/{OWN}/{pid}")
        if unmatched:
            send_long("محصولاتی که هنوز در جدول نیستند:", unmatched)

    print("\n\n".join(bad + ok + fail))


main()
