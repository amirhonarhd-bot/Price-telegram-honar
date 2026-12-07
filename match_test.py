import io
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import imagehash
import numpy as np
import requests
from bs4 import BeautifulSoup
from PIL import Image

OWN = "honaravval_gift"
SUP = "kadoland_box"
try:
    COUNT = max(10, min(int(os.environ.get("COUNT") or 300), 600))
except ValueError:
    COUNT = 300
SUP_MAX_PAGES = 400
DAYS_MARGIN = 45
PHOTOS = 3                      # حداکثر چند عکس از هر پست
BAG_WORDS = ["بگ", "ساک"]
LOW, HIGH = 1.05, 1.10          # حاشیه‌ی مجاز برای غیر بگ‌ها
STRONG_P = 40                   # حداکثر فاصله‌ی شکل (از ۲۵۶). کمتر = سخت‌گیرتر
COLOR_OK = 18                   # حداکثر فاصله‌ی رنگ (از ۲۵۵)
NEAR = 6                        # نسخه‌های تقریباً هم‌فاصله
MAYBE_P = 90

HEADERS = {"User-Agent": "Mozilla/5.0"}
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
PRICE_RE = re.compile(r"\d{1,3}(?:[/,٬]\d{3})+")


def tg(text):
    t = text
    while t:
        requests.post(
            f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
            data={"chat_id": os.environ["CHAT_ID"], "text": t[:3500],
                  "disable_web_page_preview": "true"},
            timeout=30,
        )
        t = t[3500:]


def get(url):
    for i in range(4):
        try:
            r = requests.get(url, timeout=30, headers=HEADERS)
            if r.status_code == 200:
                return r
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    return None


def parse_page(html):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for m in soup.select("div.tgme_widget_message"):
        ref = m.get("data-post")
        if not ref:
            continue
        ids = [int(ref.split("/")[1])]
        photos = []
        for a in m.select("a.tgme_widget_message_photo_wrap"):
            mm = re.search(r"/(\d+)(?:\?|$)", a.get("href", ""))
            if mm:
                ids.append(int(mm.group(1)))
            u = re.search(r"url\('([^']+)'\)", a.get("style", ""))
            if u:
                photos.append(u.group(1))
        dt = None
        tm = m.select_one("a.tgme_widget_message_date time")
        if tm and tm.get("datetime"):
            try:
                dt = datetime.fromisoformat(tm["datetime"])
            except ValueError:
                dt = None
        tx = m.select_one("div.tgme_widget_message_text")
        text = ""
        if tx:
            for br in tx.find_all("br"):
                br.replace_with("\n")
            text = tx.get_text().strip()
        out.append({"id": max(ids), "first": min(ids), "date": dt,
                    "text": text, "photos": photos})
    return out


def crawl(channel, enough, max_pages):
    found = {}
    url = f"https://t.me/s/{channel}"
    for _ in range(max_pages):
        r = get(url)
        if not r:
            break
        ws = parse_page(r.text)
        if not ws:
            break
        for w in ws:
            found[w["first"]] = w
        if enough(found):
            break
        url = f"https://t.me/s/{channel}?before={min(w['first'] for w in ws)}"
        time.sleep(0.2)
    return found


def extract(text):
    t = text.translate(DIGITS)
    allp, unit, pack = [], None, None
    for line in t.split("\n"):
        found = PRICE_RE.findall(line)
        if not found:
            continue
        vals = [int(re.sub(r"[/,٬]", "", x)) for x in found]
        allp.extend(vals)
        if unit is None and any(w in line for w in ("هر عدد", "هر یک", "هر تک")):
            unit = vals[0]
        elif pack is None and any(w in line for w in ("جین", "بسته", "پک", "کارتن")):
            pack = vals[0]
    return {"all": allp, "unit": unit, "pack": pack}


def compare(o, s):
    if o["unit"] and s["unit"]:
        return o["unit"], s["unit"], "هر عدد"
    if o["pack"] and s["pack"]:
        return o["pack"], s["pack"], "هر بسته"
    if o["all"] and s["all"] and len(o["all"]) == len(s["all"]) and len(o["all"]) > 1:
        pairs = list(zip(o["all"], s["all"]))
        a, b = min(pairs, key=lambda x: x[0] / x[1])
        return a, b, "چندقیمتی (کم‌ترین نسبت)"
    if o["all"] and s["all"]:
        return o["all"][0], s["all"][0], "اولین قیمت"
    return None


def nums(t):
    t = t.translate(DIGITS)
    t = re.sub(r"https?://\S+|09\d{9}", " ", t)
    t = PRICE_RE.sub(" ", t)
    t = re.sub(r"کد(?:\s*محصول)?\s*[:：]?\s*\d+", " ", t)
    return set(re.findall(r"\d+", t))


def title(t):
    for l in t.split("\n"):
        if re.search(r"[آ-یa-zA-Z]", l):
            return l.strip()[:45]
    return "(بدون عنوان)"


def is_bag(t):
    head = " ".join(t.split("\n")[:2])
    return any(w in head for w in BAG_WORDS)


def img_hash(url):
    for _ in range(3):
        try:
            r = requests.get(url, timeout=30, headers=HEADERS)
            if r.status_code == 200 and r.content:
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                ph = int(str(imagehash.phash(im, hash_size=16)), 16)
                th = np.asarray(im.resize((6, 6), Image.BILINEAR),
                                dtype=np.int16).reshape(-1)
                return ph, th
        except Exception:
            pass
        time.sleep(1)
    return None


def hd(a, b):
    return bin(a ^ b).count("1")


def best_pair(h1, h2):
    best = None
    for a in h1:
        for b in h2:
            d = hd(a[0], b[0])
            if best is None or d < best[0]:
                best = (d, a, b)
    if best is None:
        return None
    c = float(np.abs(best[1][1] - best[2][1]).mean())
    return best[0], c


def main():
    now = datetime.now(timezone.utc)

    def own_ok(w):
        return bool(w["photos"]) and bool(extract(w["text"])["all"])

    own_raw = crawl(OWN, lambda f: sum(1 for w in f.values() if own_ok(w)) >= COUNT + 10, 80)
    own = sorted([w for w in own_raw.values() if own_ok(w)], key=lambda w: w["id"])[-COUNT:]
    nophoto = sum(1 for w in own_raw.values() if not w["photos"] and extract(w["text"])["all"])
    if not own:
        tg("هیچ پست عکس‌دار و قیمت‌داری در کانال تو پیدا نشد.")
        return
    dates = [w["date"] for w in own if w["date"]]
    oldest = min(dates) if dates else now - timedelta(days=120)
    cutoff = oldest - timedelta(days=DAYS_MARGIN)

    def sup_enough(f):
        ds = [w["date"] for w in f.values() if w["date"]]
        return bool(ds) and min(ds) < cutoff

    sup_raw = crawl(SUP, sup_enough, SUP_MAX_PAGES)
    sup = sorted([w for w in sup_raw.values() if w["photos"] and extract(w["text"])["all"]],
                 key=lambda w: w["id"])
    tg(f"شروع: {len(own)} پست تو، {len(sup)} پست مبدأ. دانلود و محاسبه‌ی عکس‌ها...")

    urls = set()
    for w in own + sup:
        urls.update(w["photos"][:PHOTOS])
    urls = list(urls)
    with ThreadPoolExecutor(max_workers=10) as ex:
        results = list(ex.map(img_hash, urls))
    cache = dict(zip(urls, results))

    def hashes(w):
        return [cache[u] for u in w["photos"][:PHOTOS] if cache.get(u)]

    oh = {w["first"]: hashes(w) for w in own}
    sh = {w["first"]: hashes(w) for w in sup}

    superseded = set()
    for i, w in enumerate(own):
        if not oh[w["first"]]:
            continue
        for w2 in own[i + 1:]:
            if not oh[w2["first"]]:
                continue
            bp = best_pair(oh[w["first"]], oh[w2["first"]])
            if bp and bp[0] <= STRONG_P and bp[1] <= COLOR_OK:
                superseded.add(w["first"])
                break

    loss, bag_high, low, high, nomatch, warns = [], [], [], [], [], []
    ok = 0
    buckets = {"≤20": 0, "21-40": 0, "41-60": 0, "61-90": 0, "بدون": 0}
    sup_ex = {w["first"]: extract(w["text"]) for w in sup}

    for w in own:
        key = w["first"]
        if key in superseded:
            continue
        link = f"https://t.me/{OWN}/{key}"
        ti = title(w["text"])
        o = extract(w["text"])
        if not oh[key]:
            nomatch.append(f"{ti}\nعکس این پست خوانده نشد\n{link}")
            continue
        cands = []
        for sw in sup:
            if not sh[sw["first"]]:
                continue
            bp = best_pair(oh[key], sh[sw["first"]])
            if bp and bp[0] <= MAYBE_P:
                cands.append((bp[0], bp[1], sw))
        cands.sort(key=lambda x: x[0])
        if not cands:
            buckets["بدون"] += 1
            nomatch.append(f"{ti} | قیمت تو: {(o['all'] or [0])[0]:,}\nمعادل عکسی پیدا نشد\n{link}")
            continue
        p0 = cands[0][0]
        buckets["≤20" if p0 <= 20 else "21-40" if p0 <= 40 else "41-60" if p0 <= 60 else "61-90"] += 1
        conf = [c for c in cands if c[0] <= STRONG_P and c[1] <= COLOR_OK]
        if not conf:
            p, c, sw = cands[0]
            nomatch.append(f"{ti} | قیمت تو: {(o['all'] or [0])[0]:,}\n"
                           f"نزدیک‌ترین عکس: شکل {p} رنگ {c:.0f}\n{link}\n"
                           f"https://t.me/{SUP}/{sw['first']}")
            continue
        best_p = min(c[0] for c in conf)
        near = [c for c in conf if c[0] <= best_p + NEAR]
        chosen = max(near, key=lambda c: c[2]["id"])
        sw = chosen[2]
        res = compare(o, sup_ex[sw["first"]])
        if not res:
            nomatch.append(f"{ti}\nقیمت قابل مقایسه نیست\n{link}")
            continue
        op, sp, basis = res
        ratio = op / sp
        extra = ""
        others = set()
        for c in near:
            r2 = compare(o, sup_ex[c[2]["first"]])
            if r2:
                others.add(r2[1])
        if len(others) > 1:
            extra += " | نسخه‌های مبدأ: " + " / ".join(f"{x:,}" for x in sorted(others))
        a, b = nums(w["text"]), nums(sw["text"])
        if a and b and len(a & b) / len(a | b) < 0.34:
            extra += " | ⚠️ اعداد متن فرق دارد"
        line = (f"{ti}\nقیمت تو: {op:,} | مبدأ: {sp:,} ({basis}) | نسبت {ratio:.2f}"
                f" | شکل {chosen[0]} رنگ {chosen[1]:.0f}{extra}\n"
                f"تو: {link}\nمبدأ: https://t.me/{SUP}/{sw['first']}")
        bag = is_bag(w["text"])
        if bag:
            if op == sp:
                ok += 1
            elif op < sp:
                loss.append("🔻 [بگ] " + line)
            else:
                bag_high.append("🔺 [بگ، باید هم‌قیمت باشد] " + line)
        else:
            if ratio <= 1.0:
                loss.append("🔻 " + line)
            elif ratio < LOW:
                low.append("🟡 " + line)
            elif ratio <= HIGH:
                ok += 1
            else:
                high.append("🔺 " + line)

    tg(
        f"نتیجه‌ی مقایسه‌ی {len(own)} پست آخر\n"
        f"جایگزین‌شده (نسخه‌ی جدیدتر دارد): {len(superseded)}\n"
        f"پست قیمت‌دار بدون عکس (رد شد): {nophoto}\n"
        f"اوکی: {ok}\n"
        f"قیمت تو ≤ مبدأ: {len(loss)}\n"
        f"بگ گران‌تر از مبدأ: {len(bag_high)}\n"
        f"سود کمتر از ۵٪: {len(low)}\n"
        f"سود بیش از ۱۰٪: {len(high)}\n"
        f"جفت پیدا نشد: {len(nomatch)}\n\n"
        f"توزیع نزدیک‌ترین عکس‌ها (شکل): " + " | ".join(f"{k}: {v}" for k, v in buckets.items())
    )
    for head, lst in [("🔻 ضرر یا برابر مبدأ", loss), ("🔺 بگ‌های گران‌تر", bag_high),
                      ("🟡 سود کم", low), ("🔺 سود بیش از ۱۰٪", high),
                      ("❓ جفت پیدا نشد", nomatch)]:
        if lst:
            tg(f"{head} ({len(lst)}):\n\n" + "\n\n".join(lst[:40]))


main()
