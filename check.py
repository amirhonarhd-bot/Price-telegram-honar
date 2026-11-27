import os
import re
import requests
from bs4 import BeautifulSoup

OWN = "honaravval_gift"
SUP = "kadoland_box"
MIN_MARGIN = 0.0  # اگر بخواهی وقتی سودت زیر ۵٪ شد هم خبر بدهد، بنویس 0.05

PRODUCTS = [
    {"name": "جعبه مربع ۳ سایز", "own": ["مربع"], "sup": ["مربع"]},
    {"name": "جعبه پاپیون‌دار ۴ عددی",
     "own": ["پاپیوندار|پاپیون دار"], "sup": ["پاپیوندار|پاپیون دار"],
     "sup_none": ["صلیبی"]},
    {"name": "جعبه مستطیل درب‌طلقی ۴ عددی",
     "own": ["مستطیل", "طلقی"], "sup": ["مستطیل", "طلقی"],
     "own_none": ["رباندار"], "sup_none": ["رباندار"]},
    {"name": "جعبه درب‌طلقی ۶ عددی",
     "own": ["طلقی", "6 عددی|6عددی|6تایی"], "sup": ["طلقی", "6 عددی|6عددی|6تایی"],
     "own_none": ["مستطیل"], "sup_none": ["مستطیل"]},
    {"name": "گاری یلدا", "own": ["گاری"], "sup": ["گاری"]},
    {"name": "درختچه یلدا", "own": ["درختچه|درخچه"], "sup": ["درختچه|درخچه"]},
    {"name": "شمع هندوانه", "own": ["شمع هندوانه"], "sup": ["شمع هندوانه"],
     "sup_none": ["قاچ"]},
]

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def norm(t):
    t = t.translate(DIGITS)
    t = t.replace("ي", "ی").replace("ك", "ک").replace("\u200c", "").replace("_", " ")
    return t


def get_prices(t):
    found = re.findall(r"\d{1,3}(?:[/,٬]\d{3})+", t)
    return [int(re.sub(r"[/,٬]", "", f)) for f in found]


def match(t, must, none):
    for m in must:
        if not any(norm(a) in t for a in m.split("|")):
            return False
    return not any(norm(n) in t for n in none)


def fetch_posts(channel, pages):
    posts = {}
    url = f"https://t.me/s/{channel}"
    for _ in range(pages):
        r = requests.get(url, timeout=30, headers={"User-Agent": "Mozilla/5.0"})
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


def latest(posts, must, none):
    for pid in sorted(posts, reverse=True):
        t = norm(posts[pid])
        if match(t, must, none):
            prices = get_prices(t)
            if prices:
                return pid, prices
    return None, []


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
    own = fetch_posts(OWN, 4)
    sup = fetch_posts(SUP, 10)
    used = set()
    bad_lines, all_lines = [], []
    for p in PRODUCTS:
        oid, op = latest(own, p["own"], p.get("own_none", []))
        sid, sp = latest(sup, p["sup"], p.get("sup_none", []))
        if not op or not sp:
            all_lines.append(f"❔ {p['name']}: پیدا نشد")
            continue
        used.add(oid)
        for i, (a, b) in enumerate(zip(op, sp)):
            label = f" (سایز {i+1})" if len(op) > 1 else ""
            link = f"https://t.me/{OWN}/{oid}"
            line = f"{p['name']}{label}\nقیمت تو: {a:,} | تأمین‌کننده: {b:,}\n{link}"
            if a <= b * (1 + MIN_MARGIN):
                bad_lines.append("⚠️ " + line)
                all_lines.append("⚠️ " + line)
            else:
                all_lines.append("✅ " + line)

    unmatched = []
    for pid in sorted(own, reverse=True)[:70]:
        if pid not in used and get_prices(norm(own[pid])):
            lines = [l.strip() for l in own[pid].split("\n")
                     if len(re.sub(r"\W", "", l)) > 1]
            title = " | ".join(lines[:3])[:90]
            price = get_prices(norm(own[pid]))[0]
            unmatched.append(f"{title} — {price:,}\nhttps://t.me/{OWN}/{pid}")

    if bad_lines:
        send_long("قیمت این محصولات را اصلاح کن:", bad_lines)
    elif os.environ.get("ALWAYS_SEND") == "1":
        send_long("همه‌ی قیمت‌ها اوکی است:", all_lines)
    if unmatched and os.environ.get("ALWAYS_SEND") == "1":
        send_long("محصولاتی که هنوز در جدول نیستند:", unmatched)
    print("\n\n".join(all_lines))


main()
