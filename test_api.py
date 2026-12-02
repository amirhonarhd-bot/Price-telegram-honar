import os
import re
import time
import requests
from datetime import datetime, timedelta, timezone
from bs4 import BeautifulSoup

OWN = "honaravval_gift"
HOST = "https://honaravval.ir"
KEY = os.environ.get("MIXIN_API_KEY", "")
H = {"Accept": "application/json", "User-Agent": "Mozilla/5.0",
     "Authorization": "Api-Key " + KEY}
HEADERS = {"User-Agent": "Mozilla/5.0"}
DAYS = 120
MAX_PAGES = 150

DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
PRICE_RE = re.compile(r"\d{1,3}(?:[/,٬]\d{3})+")
STOP = set("""
قیمت تومان ت بسته بستهبندی بندی عددی تایی عدد ابعاد سانتی سانتیمتر متر سانت
تعداد در هر و با از به برای کد جنس کیفیت عالی ثبت سفارش تماس جهت مدل رنگ
رنگبندی نوع ارتفاع طول عرض کارتن تککارتن موجود فروش عمده یک دو سه
کانال آیدی شماره واتساپ تلگرام cm
""".split())
JOIN = [("هارد باکس", "هاردباکس"), ("پاپیون دار", "پاپیوندار"),
        ("تک سایز", "تکسایز"), ("درب طلقی", "دربطلقی"), ("در طلقی", "دربطلقی")]


def norm(t):
    t = t.translate(DIGITS)
    t = t.replace("ي", "ی").replace("ك", "ک").replace("\u200c", "").replace("_", " ")
    return t.lower()


def prices(t):
    return tuple(int(re.sub(r"[/,٬]", "", m)) for m in PRICE_RE.findall(norm(t)))


def stem(w):
    return w[:-1] if len(w) > 4 and w.endswith("ی") else w


def feats(t):
    t = norm(t)
    t = PRICE_RE.sub(" ", t)
    t = re.sub(r"https?://\S+|@\w+|\b09\d{9}\b", " ", t)
    for a, b in JOIN:
        t = t.replace(a, b)
    words = frozenset(stem(w) for w in re.findall(r"[a-zآ-ی]+", t)
                      if len(w) > 1 and w not in STOP)
    nums = frozenset(re.findall(r"\d+", t))
    return words, nums


def score(a, b):
    w1, n1 = a
    w2, n2 = b
    if not w1 or not w2:
        return 0.0
    dice = 2 * len(w1 & w2) / (len(w1) + len(w2))
    num = len(n1 & n2) / min(len(n1), len(n2)) if n1 and n2 else 0.5
    return 0.7 * dice + 0.3 * num


def title_text(text):
    lines = [l.strip() for l in text.split("\n") if re.search(r"[آ-یa-zA-Z]", l)]
    return " ".join(lines[:2])


def get(url):
    for i in range(4):
        try:
            r = requests.get(url, timeout=30, headers=HEADERS)
            if r.status_code == 200:
                return r.text
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    return None


def fetch_channel(channel, days, max_pages):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    posts = {}
    url = f"https://t.me/s/{channel}"
    for _ in range(max_pages):
        html = get(url)
        if html is None:
            break
        soup = BeautifulSoup(html, "html.parser")
        ids, oldest = [], None
        for m in soup.select("div.tgme_widget_message"):
            ref = m.get("data-post")
            if not ref:
                continue
            pid = int(ref.split("/")[1])
            ids.append(pid)
            dt = None
            tm = m.select_one("a.tgme_widget_message_date time")
            if tm and tm.get("datetime"):
                try:
                    dt = datetime.fromisoformat(tm["datetime"])
                except ValueError:
                    dt = None
            if dt and (oldest is None or dt < oldest):
                oldest = dt
            tx = m.select_one("div.tgme_widget_message_text")
            if tx and dt and dt >= cutoff:
                for br in tx.find_all("br"):
                    br.replace_with("\n")
                posts[pid] = {"date": dt, "text": tx.get_text()}
        if not ids:
            break
        if oldest and oldest < cutoff:
            break
        url = f"https://t.me/s/{channel}?before={min(ids)}"
        time.sleep(0.3)
    return posts


def find_list(d):
    if isinstance(d, list) and d and isinstance(d[0], dict) and "id" in d[0]:
        return d
    if isinstance(d, dict):
        for v in d.values():
            r = find_list(v)
            if r is not None:
                return r
    return None


def fetch_site():
    items, seen = [], set()
    for page in range(1, 40):
        r = requests.get(HOST + "/api/v4/products/", headers=H,
                         params={"page": page, "page_size": 100}, timeout=30)
        if r.status_code != 200:
            break
        lst = find_list(r.json())
        if not lst:
            break
        new = [x for x in lst if x["id"] not in seen]
        if not new:
            break
        for x in new:
            seen.add(x["id"])
            items.append(x)
        if len(lst) < 100:
            break
    return items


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
            chunk = "(ادامه)"
        chunk += "\n\n" + it
    if chunk.strip():
        send(chunk)


def fmt(t):
    return " / ".join(f"{x:,}" for x in t)


def main():
    site = fetch_site()
    posts = fetch_channel(OWN, DAYS, MAX_PAGES)
    sfeat = [(feats(str(s.get("name", ""))), s) for s in site]

    entries = {}
    for pid, p in posts.items():
        pr = prices(p["text"])
        if not pr:
            continue
        f = feats(title_text(p["text"]))
        if not f[0]:
            continue
        entries.setdefault((f, pr), []).append(pid)

    same, diff, unsure, nomatch = [], [], [], []
    used = {}
    for (f, pr), pids in entries.items():
        pid = max(pids)
        link = f"https://t.me/{OWN}/{pid}"
        title = title_text(posts[pid]["text"])[:60]
        scored = sorted(((score(f, sf), s) for sf, s in sfeat),
                        key=lambda x: x[0], reverse=True)[:2]
        if not scored:
            nomatch.append(f"❔ {title}\n{link}")
            continue
        best, s = scored[0]

        def desc(s):
            try:
                sp = int(float(s.get("price") or 0))
            except Exception:
                sp = 0
            return sp, f"{str(s.get('name'))[:40]} (شناسه {s.get('id')})"

        if best < 0.4:
            nomatch.append(f"❔ {title}\nکانال: {fmt(pr)}\n{link}")
            continue
        sp, sd = desc(s)
        if best < 0.6:
            alt = ""
            if len(scored) > 1:
                sp2, sd2 = desc(scored[1][1])
                alt = f"\nیا: {sp2:,} {sd2}"
            unsure.append(f"❔ {title}\nکانال: {fmt(pr)} | سایت: {sp:,} {sd}{alt}\n{link}")
            continue
        used.setdefault(s["id"], []).append(title)
        line = f"{title}\nکانال: {fmt(pr)} | سایت: {sp:,} {sd}\n{link}"
        if len(pr) == 1 and pr[0] == sp:
            same.append("✅ " + line)
        else:
            diff.append("🔸 " + line)

    multi = [f"شناسه {k}: " + " | ".join(v) for k, v in used.items() if len(v) > 1]

    send(f"محصولات سایت: {len(site)}\nمحصولات متمایز کانال ({DAYS} روز): {len(entries)}\n"
         f"جفت‌شده و قیمت برابر: {len(same)}\nجفت‌شده و قیمت متفاوت: {len(diff)}\n"
         f"نامطمئن: {len(unsure)}\nبدون معادل در سایت: {len(nomatch)}")
    if diff:
        send_long(f"🔸 قیمت کانال و سایت فرق دارد ({len(diff)})", diff)
    if unsure:
        send_long(f"❔ جفت‌شدن نامطمئن ({len(unsure)})", unsure)
    if multi:
        send_long("چند پست کانال به یک محصول سایت رسیده‌اند:", multi)
    if nomatch:
        send_long(f"❔ بدون معادل در سایت ({len(nomatch)})", nomatch)
    if same:
        send_long(f"✅ قیمت برابر ({len(same)})", same)


main()
