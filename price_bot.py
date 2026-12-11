import html as htmlmod
import io
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone

import imagehash
import numpy as np
import requests
from bs4 import BeautifulSoup, NavigableString, Tag
from PIL import Image

OWN = "honaravval_gift"
SUP = "kadoland_box"
BOT = os.environ["BOT_TOKEN"]
CHAT = str(os.environ["CHAT_ID"])
MANUAL = os.environ.get("MANUAL") == "1"
DEEP = os.environ.get("DEEP") == "1"
try:
    COUNT = max(10, min(int(os.environ.get("COUNT") or 300), 600))
except ValueError:
    COUNT = 300
STATE_FILE = "bot_state.json"

PHOTOS = 2
BAG_WORDS = ["بگ", "ساک"]
TLAGHI_WORDS = ["طلقی"]
TLAGHI_MARKUP = 1.05      # بگ طلقی و جلو طلقی: مبدأ × ۱.۰۵
EXTRA = 0.0               # حاشیه‌ی اضافه روی مبدأ هنگام بالا بردن قیمت (غیر بگ)
BAG_LOWER_TOO = False     # True: بگ‌های گران‌تر از مبدأ را هم پایین بیاور
MAX_CHANGE = 0.30
MAX_EDITS_PER_RUN = 25
TOL = 500
STRONG_P = 40             # شباهت زیاد: فاصله‌ی شکل (از ۲۵۶)
COLOR_OK = 18             # شباهت زیاد: فاصله‌ی رنگ (از ۲۵۵)
NEAR = 6
LOOSE_P = 110             # برای پیشنهاد دادن، تا این فاصله را هم نشان بده
SUG_K = 3
REVIEW_PER_RUN = 60 if MANUAL else 20
SUP_FAST_PAGES = 10
SUP_MAX_PAGES = 400
DAYS_MARGIN = 45
SUP_KEEP_DAYS = 260

NEEDS = ("todo", "pending", "unmatched")
WAITING = ("review", "await_reply")
ACTIVE = ("approved", "todo", "pending", "unmatched", "review", "await_reply")

HEADERS = {"User-Agent": "Mozilla/5.0"}
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
PERS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
ARAB = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
PRICE_RE = re.compile(r"\d{1,3}(?:[/,٬]\d{3})+")
NUM = "0-9۰-۹٠-٩"
TOK = re.compile(rf"[{NUM}]{{1,3}}(?:[/,٬][{NUM}]{{3}})+")
UNIT_W = ("هر عدد", "هر یک", "هر تک")
PACK_W = ("جین", "بسته", "پک", "کارتن")
STOPW = set("""
قیمت تومان بسته بندی بستهبندی تعداد عدد جین ابعاد جنس کد محصول ثبت سفارش استعلام موجودی
تماس کانال تلگرام هنراول عمده سانتی متر سانتیمتر ارتفاع رنگ رنگبندی جور مدل کیفیت عالی
""".split())
TAGMAP = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u", "s": "s",
          "del": "s", "strike": "s", "code": "code", "pre": "pre",
          "tg-spoiler": "tg-spoiler", "blockquote": "blockquote"}

INTRO = (
    "از این به بعد هر محصول تو را با یک «جفت پیشنهادی» جدا می‌فرستم و زیرش سه دکمه هست:\n"
    "✅ درست است ← جفت ثبت می‌شود\n"
    "❌ نادرست ← روی همان پیام ریپلای کن و لینک درست کادولند را بفرست\n"
    "🚫 در کادولند نیست ← قیمتش دستی می‌ماند\n"
    "به جای دکمه‌ی ❌ می‌توانی مستقیم لینک را روی پیام ریپلای کنی یا بنویسی «نیست».\n"
    "توجه: دکمه‌ها و ریپلای در اجرای بعدی ربات (حداکثر ۱۰ دقیقه) اثر می‌کنند. "
    "برای سریع‌تر شدن Run workflow را بزن."
)

HELP_ALL = (
    "دکمه‌ها: زیر هر جفت پیشنهادی ✅ / ❌ / 🚫 هست.\n"
    "ریپلای: روی پیام جفت، لینک درست کادولند یا «نیست» را ریپلای کن.\n\n"
    "دستورها:\n"
    "جفت 757 7011  ← معرفی جفت (پست تو، پست کادولند)\n"
    "ندارد 757 | ندارد همه  ← محصول در کادولند نیست\n"
    "رد 12  ← جفت تأییدشده را لغو کن\n"
    "لیست  ← دوباره فرستادن موارد منتظر تأیید\n"
    "روشن | روشن 5 | خاموش  ← ویرایش خودکار قیمت\n"
    "تایید قیمت 12  ← اجازه‌ی تغییر بیش از ۳۰٪ برای یک پست\n"
    "گزارش  ← چک‌اپ همه‌ی جفت‌ها\n"
    "وضعیت  ← خلاصه‌ی وضعیت"
)


# ---------- ابزارهای عمومی ----------
def tg(text):
    t = text
    while t:
        requests.post(
            f"https://api.telegram.org/bot{BOT}/sendMessage",
            data={"chat_id": CHAT, "text": t[:3500], "disable_web_page_preview": "true"},
            timeout=30,
        )
        t = t[3500:]


def tg_btn(text, keyboard):
    try:
        r = requests.post(
            f"https://api.telegram.org/bot{BOT}/sendMessage",
            data={"chat_id": CHAT, "text": text[:4000], "disable_web_page_preview": "true",
                  "reply_markup": json.dumps(keyboard)},
            timeout=30,
        )
        js = r.json()
        if js.get("ok"):
            return js["result"]["message_id"]
    except Exception:
        pass
    return None


def edit_msg(mid, text, keyboard=None):
    data = {"chat_id": CHAT, "message_id": mid, "text": text[:4000],
            "disable_web_page_preview": "true",
            "reply_markup": json.dumps(keyboard if keyboard else {"inline_keyboard": []})}
    try:
        requests.post(f"https://api.telegram.org/bot{BOT}/editMessageText", data=data, timeout=30)
    except Exception:
        pass


def answer_cb(cid, text):
    try:
        requests.post(f"https://api.telegram.org/bot{BOT}/answerCallbackQuery",
                      data={"callback_query_id": cid, "text": text[:150]}, timeout=15)
    except Exception:
        pass


def kb(key, with_ok=True):
    rows = []
    if with_ok:
        rows.append([{"text": "✅ درست است", "callback_data": f"ok:{key}"},
                     {"text": "❌ نادرست", "callback_data": f"no:{key}"}])
    rows.append([{"text": "🚫 در کادولند نیست", "callback_data": f"none:{key}"}])
    return {"inline_keyboard": rows}


def send_long(header, items):
    chunk = header
    for it in items:
        if len(chunk) + len(it) + 2 > 3500:
            tg(chunk)
            chunk = "(ادامه)"
        chunk += "\n\n" + it
    if chunk.strip():
        tg(chunk)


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


def fl(lst):
    return " / ".join(f"{x:,}" for x in lst)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            raw = f.read()
        return raw, json.loads(raw)
    except Exception:
        return "", {}


def save_state(raw0, state):
    raw = json.dumps(state, ensure_ascii=False, separators=(",", ":"), sort_keys=True)
    if raw != raw0:
        with open(STATE_FILE, "w", encoding="utf-8") as f:
            f.write(raw)


# ---------- خواندن کانال‌ها ----------
def conv(node):
    out = []
    for ch in node.children:
        if isinstance(ch, NavigableString):
            out.append(htmlmod.escape(str(ch), quote=False))
        elif isinstance(ch, Tag):
            n = ch.name
            cls = ch.get("class") or []
            if n == "br":
                out.append("\n")
            elif n == "i" and "emoji" in cls:
                out.append(htmlmod.escape(ch.get_text(), quote=False))
            elif n == "a":
                href = ch.get("href", "") or ""
                plain = ch.get_text()
                inner = conv(ch)
                if (href.startswith(("http://", "https://")) and plain.strip() != href.strip()
                        and not plain.startswith(("#", "@")) and "?q=" not in href):
                    out.append(f'<a href="{htmlmod.escape(href, quote=True)}">{inner}</a>')
                else:
                    out.append(inner)
            elif n in TAGMAP:
                t = TAGMAP[n]
                out.append(f"<{t}>{conv(ch)}</{t}>")
            else:
                out.append(conv(ch))
    return "".join(out)


def parse_page(page_html):
    soup = BeautifulSoup(page_html, "html.parser")
    out = []
    for m in soup.select("div.tgme_widget_message"):
        ref = m.get("data-post")
        if not ref:
            continue
        main = int(ref.split("/")[1])
        ids = {main}
        photos = []
        for a in m.select("a.tgme_widget_message_photo_wrap"):
            mm = re.search(r"/(\d+)(?:\?|$)", a.get("href", ""))
            if mm:
                ids.add(int(mm.group(1)))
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
        text, thtml = "", ""
        if tx:
            thtml = conv(tx).strip()
            for br in tx.find_all("br"):
                br.replace_with("\n")
            text = tx.get_text().strip()
        out.append({"id": main, "ids": sorted(ids), "date": dt,
                    "text": text, "html": thtml, "photos": photos})
    return out


def crawl(channel, stop, max_pages):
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
            found[w["id"]] = w
        if stop(found, ws):
            break
        url = f"https://t.me/s/{channel}?before={min(min(w['ids']) for w in ws)}"
        time.sleep(0.2)
    return found


def fetch_widget(channel, mid):
    r = get(f"https://t.me/s/{channel}/{mid}")
    if not r:
        return None
    for w in parse_page(r.text):
        if w["id"] == mid or mid in w["ids"]:
            return w
    return None


# ---------- قیمت‌ها ----------
def extract(text):
    t = text.translate(DIGITS)
    allp, unit, pack = [], None, None
    for line in t.split("\n"):
        found = PRICE_RE.findall(line)
        if not found:
            continue
        vals = [int(re.sub(r"[/,٬]", "", x)) for x in found]
        allp.extend(vals)
        if unit is None and any(w in line for w in UNIT_W):
            unit = vals[0]
        elif pack is None and any(w in line for w in PACK_W):
            pack = vals[0]
    return {"all": allp, "unit": unit, "pack": pack}


def pick(o, s):
    if o["unit"] and s.get("unit"):
        return [o["unit"]], [s["unit"]], "unit"
    if o["pack"] and s.get("pack"):
        return [o["pack"]], [s["pack"]], "pack"
    if o["all"] and s.get("all") and len(o["all"]) == len(s["all"]):
        return list(o["all"]), list(s["all"]), "all"
    if o["all"] and s.get("all"):
        return [o["all"][0]], [s["all"][0]], "first"
    return None


def values(ex, basis, n=None):
    if basis == "unit":
        v = [ex["unit"]] if ex.get("unit") else None
    elif basis == "pack":
        v = [ex["pack"]] if ex.get("pack") else None
    elif basis == "all":
        v = list(ex["all"]) if ex.get("all") else None
    else:
        v = [ex["all"][0]] if ex.get("all") else None
    if v is None:
        return None
    if n is not None and len(v) != n:
        return None
    return v


def pack_price(o, new_unit):
    if o["unit"] and o["pack"]:
        n = o["pack"] / o["unit"]
        if abs(n - round(n)) < 0.02 and round(n) > 1:
            return int(round(n)) * new_unit
    return None


def rnd(v):
    step = 500 if v < 100000 else 1000
    return int(round(v / step) * step)


def nums(t):
    t = t.translate(DIGITS)
    t = re.sub(r"https?://\S+|09\d{9}", " ", t)
    t = PRICE_RE.sub(" ", t)
    t = re.sub(r"کد(?:\s*محصول)?\s*[:：]?\s*\d+", " ", t)
    return set(re.findall(r"\d+", t))


def toks(text):
    t = text.translate(DIGITS).replace("_", " ").lower()
    t = PRICE_RE.sub(" ", t)
    t = re.sub(r"https?://\S+|@\w+|09\d{9}", " ", t)
    return sorted(set(w for w in re.findall(r"[a-zآ-ی0-9]+", t)
                      if len(w) > 1 and w not in STOPW))


def jac(a, b):
    a, b = set(a), set(b)
    if not a or not b:
        return None
    return len(a & b) / len(a | b)


def title(t):
    for l in t.split("\n"):
        if re.search(r"[آ-یa-zA-Z]", l):
            return l.strip()[:45]
    return "(بدون عنوان)"


def head(t):
    return " ".join(t.split("\n")[:3]).replace("_", " ")


def kind_of(text):
    h = head(text)
    if any(w in h for w in BAG_WORDS):
        return "bag_t" if any(w in h for w in TLAGHI_WORDS) else "bag"
    return "other"


def plan(kind, ol, sl):
    """قیمت‌های جدید: فقط قیمت‌های کمتر از مبدأ بالا می‌روند."""
    res, changed = [], False
    for a, s in zip(ol, sl):
        if kind == "bag":
            base = s
        elif kind == "bag_t":
            base = rnd(s * TLAGHI_MARKUP)
        else:
            base = rnd(s * (1 + EXTRA)) if EXTRA > 0 else s
        low = a < base - TOL
        high = kind != "other" and BAG_LOWER_TOO and a > base + TOL
        if low or high:
            res.append(base)
            changed = True
        else:
            res.append(a)
    return res, changed


# ---------- جایگزینی قیمت در متن ----------
def fmt_like(tok, value):
    sep = "/" if "/" in tok else ("٬" if "٬" in tok else ",")
    s = f"{value:,}".replace(",", sep)
    if any(c in tok for c in "۰۱۲۳۴۵۶۷۸۹"):
        s = s.translate(PERS)
    elif any(c in tok for c in "٠١٢٣٤٥٦٧٨٩"):
        s = s.translate(ARAB)
    return s


def find_tokens(parts):
    toks_, lines = [], [""]
    for pi, p in enumerate(parts):
        if pi % 2 == 1:
            continue
        pos = 0
        for si, seg in enumerate(p.split("\n")):
            if si > 0:
                lines.append("")
                pos += 1
            for m in TOK.finditer(seg):
                toks_.append((len(lines) - 1, pi, pos + m.start(), pos + m.end(), m.group(0)))
            lines[-1] += seg
            pos += len(seg)
    return toks_, lines


def apply_prices(html_text, basis, new_vals, new_pack=None):
    parts = re.split(r"(<[^>]+>)", html_text)
    tk, lines = find_tokens(parts)
    if not tk:
        return None, False
    by_line = {}
    for t in tk:
        by_line.setdefault(t[0], []).append(t)
    unit_t = pack_t = None
    for ln in sorted(by_line):
        line = lines[ln]
        first = by_line[ln][0]
        if unit_t is None and any(w in line for w in UNIT_W):
            unit_t = first
        elif pack_t is None and any(w in line for w in PACK_W):
            pack_t = first
    targets = []
    if basis == "unit":
        if unit_t is None:
            return None, False
        targets.append((unit_t, new_vals[0]))
        if pack_t is not None and new_pack:
            targets.append((pack_t, new_pack))
    elif basis == "pack":
        if pack_t is None:
            return None, False
        targets.append((pack_t, new_vals[0]))
    elif basis == "all":
        if len(tk) != len(new_vals):
            return None, False
        targets = list(zip(tk, new_vals))
    else:
        targets = [(tk[0], new_vals[0])]
    pack_left = pack_t is not None and pack_t not in [t for t, _ in targets]
    for (ln, pi, s, e, tok), val in sorted(targets, key=lambda x: (x[0][1], x[0][2]), reverse=True):
        parts[pi] = parts[pi][:s] + fmt_like(tok, int(val)) + parts[pi][e:]
    return "".join(parts), pack_left


def edit_post(w, new_html):
    mid = w["id"]
    methods = (["editMessageCaption", "editMessageText"] if w["photos"]
               else ["editMessageText", "editMessageCaption"])
    err = ""
    for m in methods:
        field = "caption" if m == "editMessageCaption" else "text"
        data = {"chat_id": "@" + OWN, "message_id": mid, field: new_html, "parse_mode": "HTML"}
        if m == "editMessageText":
            data["disable_web_page_preview"] = "true"
        try:
            r = requests.post(f"https://api.telegram.org/bot{BOT}/{m}", data=data, timeout=30)
            js = r.json()
        except Exception as e:
            err = type(e).__name__
            continue
        if js.get("ok"):
            return True, ""
        d = js.get("description", "")
        if "not modified" in d:
            return True, "nm"
        err = d
    return False, err


# ---------- عکس‌ها ----------
def img_hash(url):
    for _ in range(3):
        try:
            r = requests.get(url, timeout=30, headers=HEADERS)
            if r.status_code == 200 and r.content:
                im = Image.open(io.BytesIO(r.content)).convert("RGB")
                ph = int(str(imagehash.phash(im, hash_size=16)), 16)
                w_, h_ = im.size
                cr = im.crop((int(w_ * 0.1), int(h_ * 0.1), int(w_ * 0.9), int(h_ * 0.9)))
                pc = int(str(imagehash.phash(cr, hash_size=16)), 16)
                th = np.asarray(im.resize((6, 6), Image.BILINEAR), dtype=np.int16).reshape(-1)
                return (ph, th, pc)
        except Exception:
            pass
        time.sleep(1)
    return None


def enc(h):
    return [format(h[0], "064x"), h[1].astype(np.uint8).tobytes().hex(), format(h[2], "064x")]


def dec(e):
    ph = int(e[0], 16)
    th = np.frombuffer(bytes.fromhex(e[1]), dtype=np.uint8).astype(np.int16)
    pc = int(e[2], 16) if len(e) > 2 else None
    return (ph, th, pc)


def hd(a, b):
    return bin(a ^ b).count("1")


def best_pair(h1, h2):
    best = None
    for a in h1:
        for b in h2:
            d = hd(a[0], b[0])
            if a[2] is not None and b[2] is not None:
                d = min(d, hd(a[2], b[2]))
            if best is None or d < best[0]:
                best = (d, a, b)
    if best is None:
        return None
    return best[0], float(np.abs(best[1][1] - best[2][1]).mean())


def hash_posts(posts):
    urls = []
    for w in posts:
        urls.extend(w["photos"][:PHOTOS])
    urls = list(dict.fromkeys(urls))
    with ThreadPoolExecutor(max_workers=10) as ex:
        res = dict(zip(urls, ex.map(img_hash, urls)))
    return {w["id"]: [res[u] for u in w["photos"][:PHOTOS] if res.get(u)] for w in posts}


def to_dec(v):
    return {"h": [dec(e) for e in v["h"]], "ex": v["ex"], "ti": v["ti"],
            "n": set(v["n"]), "w": v.get("w", [])}


def sup_record(w, ex, hs):
    return {"d": (w["date"] or datetime.now(timezone.utc)).isoformat(), "ex": ex,
            "ti": title(w["text"]), "n": sorted(nums(w["text"])), "w": toks(w["text"]),
            "h": [enc(x) for x in hs], "v": 2}


def fetch_sup_post(mid, cache):
    w = fetch_widget(SUP, mid)
    if not w:
        return None
    ex = extract(w["text"])
    if not w["photos"] or not ex["all"]:
        return None
    hs = hash_posts([w]).get(w["id"])
    if not hs:
        return None
    cache[str(w["id"])] = sup_record(w, ex, hs)
    return w["id"]


def rank(hs, wset, nset, sup_dec, k=SUG_K):
    out = []
    for sid, rec in sup_dec.items():
        bp = best_pair(hs, rec["h"])
        if not bp or bp[0] > LOOSE_P:
            continue
        d, c = bp
        score = d + 0.5 * c
        j = jac(nset, rec["n"])
        if j is not None and j < 0.34:
            score += 10
        sw = rec.get("w")
        if sw and wset:
            a, b = set(wset), set(sw)
            score -= 12 * len(a & b) / len(a | b)
        out.append((score, d, c, sid))
    out.sort()
    return out[:k]


def newest_src(p, sup_dec):
    base = p["src"]
    refs = [dec(e) for e in p.get("sh", [])]
    base_n = (sup_dec.get(base) or {}).get("n", set())
    if refs:
        found = []
        for sid, rec in sup_dec.items():
            if sid <= base:
                continue
            bp = best_pair(refs, rec["h"])
            if bp and bp[0] <= STRONG_P and bp[1] <= COLOR_OK:
                j = jac(base_n, rec["n"])
                if j is None or j >= 0.34:
                    found.append((bp[0], sid))
        if found:
            bd = min(d for d, _ in found)
            sid = max(s for d, s in found if d <= bd + NEAR)
            return sid, sup_dec[sid]
    return base, sup_dec.get(base)


def make_pair(w, sid, srec, dist, st):
    o = extract(w["text"])
    res = pick(o, srec["ex"])
    if not res:
        return None
    ol, sl, basis = res
    return {"src": sid, "basis": basis, "state": st, "title": title(w["text"]),
            "sh": srec["h"][:2], "own_p": ol, "src_p": sl,
            "gap": [a - b for a, b in zip(ol, sl)], "dist": [dist[0], round(dist[1], 1)],
            "sent": True}


# ---------- گزارش ----------
def build_report(pairs, own_cur, sup_dec):
    cnt = {}
    for p in pairs.values():
        cnt[p.get("state")] = cnt.get(p.get("state"), 0) + 1
    unm, low, odd, bas = [], [], [], []
    for k in sorted(pairs, key=int):
        p = pairs[k]
        link = f"https://t.me/{OWN}/{k}"
        if p.get("state") in NEEDS + WAITING:
            unm.append(f"#{k} {p.get('title', '')}\n{link}")
            continue
        if p.get("state") != "approved":
            continue
        w = own_cur.get(k)
        if not w:
            continue
        sid, srec = newest_src(p, sup_dec)
        if not srec:
            odd.append(f"#{k} {p['title']}: پست مبدأ در حافظه نیست\n{link}")
            continue
        n = len(p["src_p"])
        ol = values(extract(w["text"]), p["basis"], n)
        sl = values(srec["ex"], p["basis"], n)
        if not ol or not sl:
            odd.append(f"#{k} {p['title']}: قیمت خوانده نشد (نوع قیمت یا تعداد قیمت‌ها فرق کرده)\n{link}")
            continue
        if p["basis"] in ("first", "all"):
            bas.append(f"#{k} {p['title']} (نوع مقایسه: {p['basis']})\n{link}")
        r = [a / s for a, s in zip(ol, sl) if s]
        if not r:
            continue
        line = f"#{k} {p['title']}\nتو: {fl(ol)} | مبدأ: {fl(sl)}\n{link}\nhttps://t.me/{SUP}/{sid}"
        if min(r) < 1.0:
            low.append("🔻 " + line)
        elif max(r) > 1.8:
            odd.append("⚠️ نسبت غیرعادی (جفت یا نوع قیمت را چک کن)\n" + line)
    head_txt = ("گزارش جفت‌ها: " + " | ".join(f"{k}: {v}" for k, v in sorted(cnt.items()))
                + f"\nقیمت تو کمتر از مبدأ: {len(low)} | مشکوک: {len(odd)}"
                + f" | منتظر تعیین جفت: {len(unm)} | مقایسه‌ی غیرقطعی: {len(bas)}")
    parts = [head_txt]
    for t, lst in (("🔻 قیمت کمتر از مبدأ", low), ("⚠️ مشکوک", odd),
                   ("❓ منتظر تعیین جفت (برای دیدن دوباره‌ی پیام‌ها بنویس: لیست)", unm),
                   ("مقایسه‌ی غیرقطعی (عدد/جین)", bas)):
        if lst:
            parts.append(f"{t} ({len(lst)}):\n\n" + "\n\n".join(lst[:30]))
    return "\n\n".join(parts)


# ---------- پیام جفت پیشنهادی ----------
def review_text(k, w, cands, sup_dec):
    o = extract(w["text"])
    lines = [f"🔎 جفت پیشنهادی #{k}", title(w["text"]),
             f"قیمت تو: {fl(o['all'][:3]) or '—'}"]
    if not cands:
        lines.append("\nمعادل عکسی در کادولند پیدا نشد.")
        lines.append(f"هنراول: https://t.me/{OWN}/{k}")
        lines.append("\nاگر در کادولند هست، لینکش را روی همین پیام ریپلای کن. "
                     "اگر نیست، دکمه‌ی پایین را بزن یا بنویس «نیست».")
        return "\n".join(lines)
    score, d, c, sid = cands[0]
    strong = d <= STRONG_P and c <= COLOR_OK
    ex = sup_dec[sid]["ex"]["all"][:3]
    lines.append(f"قیمت کادولند: {fl(ex) or '—'}")
    lines.append(f"\nهنراول: https://t.me/{OWN}/{k}")
    lines.append(f"کادولند: https://t.me/{SUP}/{sid}")
    lines.append(("شباهت عکس: زیاد" if strong else "شباهت عکس: کم (احتمالاً در کادولند نیست)")
                 + f" (شکل {d} رنگ {c:.0f})")
    if len(cands) > 1:
        lines.append("گزینه‌های بعدی: " + " | ".join(f"https://t.me/{SUP}/{x[3]}" for x in cands[1:]))
    lines.append("\nدرست است؟ دکمه را بزن. اگر نادرست است، لینک درست کادولند را روی همین پیام "
                 "ریپلای کن یا بنویس «نیست».")
    return "\n".join(lines)


# ---------- دستورها ----------
def get_updates(offset):
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{BOT}/getUpdates",
            params={"offset": offset, "timeout": 0,
                    "allowed_updates": json.dumps(["message", "callback_query"])},
            timeout=30,
        )
        return r.json().get("result", []) if r.status_code == 200 else []
    except Exception:
        return []


def parse_cmd(text):
    t = text.translate(DIGITS).replace("ي", "ی").replace("ك", "ک")
    t = t.replace("أ", "ا").replace("\u200c", " ").strip()
    ns = [int(x) for x in re.findall(r"\d+", t)]
    if t.startswith("راهنما"):
        return "help", None
    if t.startswith("لیست"):
        return "list", None
    if re.match(r"^(جفت\s+)?(ندارد|نداره)", t):
        return "nopair", ("all" if "همه" in t else ns)
    if t.startswith("تایید قیمت"):
        return "force", ns
    if t.startswith("رد"):
        return "reject", ns
    if t.startswith("جفت"):
        return "pair", ns
    if t.startswith("روشن"):
        return "on", (ns[0] if ns else None)
    if t.startswith("خاموش"):
        return "off", None
    if t.startswith("گزارش"):
        return "report", None
    if t.startswith("وضعیت"):
        return "status", None
    return None


def run(state):
    now = datetime.now(timezone.utc)
    for k, v in (("offset", 0), ("live", False), ("budget", None), ("pairs", {}),
                 ("sup", {}), ("force", {}), ("notified", {}), ("msgmap", {})):
        state.setdefault(k, v)
    pairs, cache, notified, msgmap = state["pairs"], state["sup"], state["notified"], state["msgmap"]
    first_run = "own_seen" not in state

    # --- خواندن کانال خودت ---
    def own_valid(w):
        return bool(w["photos"]) and bool(extract(w["text"])["all"])

    if first_run:
        stop = lambda f, ws: sum(1 for w in f.values() if own_valid(w)) >= COUNT + 10
    else:
        need = [int(k) for k, p in pairs.items() if p.get("state") in ACTIVE]
        low = min(need + [state["own_seen"]])
        stop = lambda f, ws: min(min(w["ids"]) for w in ws) <= low
    own_raw = crawl(OWN, stop, 150)
    if not own_raw:
        tg("خواندن کانال تلگرام تو ناموفق بود. این بار چیزی بررسی نشد.")
        return
    valid_own = sorted([w for w in own_raw.values() if own_valid(w)], key=lambda w: w["id"])
    if first_run:
        todo = valid_own[-COUNT:]
    else:
        todo = [w for w in valid_own if w["id"] > state["own_seen"] and str(w["id"]) not in pairs]

    # --- خواندن کانال مبدأ و به‌روزرسانی حافظه ---
    deep = first_run or DEEP or not cache
    if deep:
        ds = [w["date"] for w in todo if w["date"]]
        base = min(ds) if ds else now - timedelta(days=120)
        if DEEP and not first_run:
            base = min(base, now - timedelta(days=150))
        cutoff = base - timedelta(days=DAYS_MARGIN)
        sup_raw = crawl(SUP, lambda f, ws: any(w["date"] and w["date"] < cutoff for w in ws),
                        SUP_MAX_PAGES)
    else:
        sup_raw = crawl(SUP, lambda f, ws: False, SUP_FAST_PAGES)
    if not sup_raw:
        tg("خواندن کانال مبدأ ناموفق بود. این بار چیزی بررسی نشد.")
        return

    new_list = []
    for w in sup_raw.values():
        ex = extract(w["text"])
        if not w["photos"] or not ex["all"]:
            continue
        rec = cache.get(str(w["id"]))
        if rec and rec.get("h") and rec.get("v") == 2:
            rec["ex"] = ex
            rec["ti"] = title(w["text"])
            rec["n"] = sorted(nums(w["text"]))
            rec["w"] = toks(w["text"])
            if w["date"]:
                rec["d"] = w["date"].isoformat()
        else:
            new_list.append((w, ex))
    if new_list:
        hs_all = hash_posts([w for w, _ in new_list])
        for w, ex in new_list:
            h = hs_all.get(w["id"])
            if h:
                cache[str(w["id"])] = sup_record(w, ex, h)
    limit = (now - timedelta(days=SUP_KEEP_DAYS)).isoformat()
    for k in [k for k, v in cache.items() if v.get("d", "") < limit]:
        del cache[k]
    sup_dec = {int(k): to_dec(v) for k, v in cache.items() if v.get("h")}

    own_cur = {str(w["id"]): w for w in own_raw.values()}
    own_by_any = {str(i): w for w in own_raw.values() for i in w["ids"]}
    acks = []
    show_list = False

    def make_final(a, b):
        w = own_by_any.get(str(a)) or fetch_widget(OWN, int(a))
        if not w:
            return None, f"پست {a} در کانال تو پیدا نشد."
        own_cur[str(w["id"])] = w
        own_by_any[str(a)] = w
        sid = int(b)
        srec = cache.get(str(sid))
        if not srec or not srec.get("h"):
            got = fetch_sup_post(sid, cache)
            if not got:
                return None, (f"پست کادولند {b} پیدا نشد یا عکس یا قیمت ندارد "
                              "(عدد آخر لینک پست را بفرست).")
            sid = got
            srec = cache[str(sid)]
        sup_dec[sid] = to_dec(srec)
        hs = hash_posts([w]).get(w["id"]) or []
        dist = best_pair(hs, sup_dec[sid]["h"]) if hs else None
        p = make_pair(w, sid, srec, dist or (0, 0), "approved")
        if not p:
            return None, ("قیمت دو پست قابل مقایسه نیست (مثلاً یکی قیمت هر عدد دارد و دیگری "
                          "فقط قیمت جین). فعلاً دستی عوضش کن.")
        old = pairs.get(str(w["id"]), {})
        p["msg"] = old.get("msg")
        pairs[str(w["id"])] = p
        return p, None

    def prices_line(p):
        s = f"قیمت تو: {fl(p['own_p'])} | مبدأ: {fl(p['src_p'])}"
        try:
            if any(s_ and (a_ / s_ > 2.5 or a_ / s_ < 0.4) for a_, s_ in zip(p["own_p"], p["src_p"])):
                s += "\n⚠️ نسبت قیمت‌ها غیرعادی است؛ مطمئنی جفت درست است؟"
        except Exception:
            pass
        return s

    def handle_cb(cq):
        msg = cq.get("message") or {}
        if str((msg.get("chat") or {}).get("id")) != CHAT:
            return
        data = cq.get("data") or ""
        mid = msg.get("message_id")
        old_text = msg.get("text") or ""
        if ":" not in data:
            return
        act, k = data.split(":", 1)
        p = pairs.get(k)
        cid = cq.get("id")
        if not p or p.get("state") not in WAITING + NEEDS:
            answer_cb(cid, "قبلاً تعیین تکلیف شده")
            return
        if act == "ok":
            cand = p.get("cand")
            if not cand:
                answer_cb(cid, "پیشنهادی برای تأیید نبود")
                return
            newp, err = make_final(k, cand)
            if newp is None:
                p["state"] = "await_reply"
                edit_msg(mid, old_text + "\n\n⚠️ " + err + "\nلینک درست کادولند را روی همین پیام "
                         "ریپلای کن یا بنویس نیست.", kb(k, False))
                answer_cb(cid, "مشکل: " + err[:80])
            else:
                newp["msg"] = mid
                edit_msg(mid, old_text + "\n\n✅ جفت تأیید شد.\n" + prices_line(newp))
                answer_cb(cid, "ثبت شد")
        elif act == "no":
            p["state"] = "await_reply"
            edit_msg(mid, old_text + "\n\n❌ نادرست. لینک درست کادولند را روی همین پیام ریپلای "
                     "کن، یا بنویس «نیست».", kb(k, False))
            answer_cb(cid, "لینک درست را ریپلای کن")
        elif act == "none":
            p["state"] = "nopair"
            edit_msg(mid, old_text + "\n\n🚫 در کادولند نیست (ثبت شد، قیمت دستی می‌ماند).")
            answer_cb(cid, "ثبت شد")

    # --- دکمه‌ها، ریپلای‌ها و دستورهای تو ---
    for u in get_updates(state["offset"]):
        state["offset"] = max(state["offset"], u["update_id"] + 1)
        cq = u.get("callback_query")
        if cq:
            handle_cb(cq)
            continue
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != CHAT:
            continue
        txt = m.get("text") or ""
        rm = m.get("reply_to_message")
        if rm and msgmap.get(str(rm.get("message_id"))):
            k = msgmap[str(rm["message_id"])]
            t = txt.translate(DIGITS)
            if re.search(r"نیست|ندارد|نداره|ندارم", t):
                if k in pairs:
                    pairs[k]["state"] = "nopair"
                acks.append(f"✅ #{k}: در کادولند نیست (ثبت شد، قیمت دستی می‌ماند).")
            else:
                nn = [int(x) for x in re.findall(r"\d+", t) if len(x) >= 3]
                if not nn:
                    acks.append("لینک یا شماره‌ی پست کادولند را روی پیام ریپلای کن، یا بنویس نیست.")
                else:
                    newp, err = make_final(k, nn[-1])
                    if newp is None:
                        acks.append(f"❌ #{k}: {err}")
                    else:
                        acks.append(f"✅ جفت ثبت شد: #{k} ← کادولند {newp['src']}\n{prices_line(newp)}")
            continue
        cmd = parse_cmd(txt)
        if not cmd:
            continue
        act, arg = cmd
        if act == "reject":
            okc, bad = 0, []
            for n in arg:
                p = pairs.get(str(n))
                if p and p.get("state") in ("approved", "rejected"):
                    p["state"] = "rejected"
                    okc += 1
                else:
                    bad.append(str(n))
            acks.append(f"🚫 جفت لغو شد: {okc}" + (f"\nپیدا نشد: {' '.join(bad)}" if bad else ""))
        elif act == "nopair":
            if arg == "all":
                keys = [k for k, p in pairs.items() if p.get("state") in NEEDS + WAITING]
            else:
                keys = [str(n) for n in arg]
            okc, bad = 0, []
            for k in keys:
                p = pairs.get(k)
                if p and p.get("state") in NEEDS + WAITING + ("nopair",):
                    p["state"] = "nopair"
                    okc += 1
                else:
                    bad.append(k)
            acks.append(f"✅ {okc} محصول «بدون جفت» ثبت شد؛ قیمتشان دستی می‌ماند."
                        + (f"\nپیدا نشد یا در وضعیت دیگری است: {' '.join(bad)}" if bad else ""))
        elif act == "pair":
            if len(arg) < 2:
                acks.append("فرمت درست: جفت شماره_پست_تو شماره_پست_کادولند\nمثال: جفت 757 7011")
                continue
            newp, err = make_final(arg[0], arg[1])
            if newp is None:
                acks.append(f"❌ {err}")
            else:
                acks.append(f"✅ جفت ثبت شد: #{arg[0]} ← کادولند {newp['src']}\n{prices_line(newp)}")
        elif act == "force":
            for n in arg:
                state["force"][str(n)] = True
            acks.append("اجازه‌ی عبور از محدودیت برای: " + " ".join(str(n) for n in arg))
        elif act == "on":
            state["live"] = True
            state["budget"] = arg
            acks.append("🟢 ویرایش خودکار روشن شد" + (f" (فقط {arg} ویرایش)" if arg else ""))
        elif act == "off":
            state["live"] = False
            acks.append("🔴 ویرایش خودکار خاموش شد")
        elif act == "report":
            acks.append(build_report(pairs, own_cur, sup_dec))
        elif act == "list":
            show_list = True
        elif act == "help":
            acks.append(HELP_ALL)
        elif act == "status":
            cnt = {}
            for p in pairs.values():
                cnt[p.get("state")] = cnt.get(p.get("state"), 0) + 1
            acks.append(f"وضعیت: ویرایش خودکار {'روشن' if state['live'] else 'خاموش'}"
                        f" | سهمیه: {state['budget'] if state['budget'] is not None else 'نامحدود'}\n"
                        + " | ".join(f"{k}: {v}" for k, v in sorted(cnt.items())))

    # --- پست‌های جدید ---
    report = []
    if todo:
        oh = hash_posts(todo)
        skip = set()
        for i, w in enumerate(todo):
            if not oh.get(w["id"]):
                continue
            for w2 in todo[i + 1:]:
                if oh.get(w2["id"]):
                    bp = best_pair(oh[w["id"]], oh[w2["id"]])
                    if bp and bp[0] <= STRONG_P and bp[1] <= COLOR_OK:
                        skip.add(w["id"])
                        break
        n_new = 0
        for w in todo:
            key = str(w["id"])
            if w["id"] in skip:
                pairs[key] = {"state": "superseded", "sent": True}
                continue
            pairs[key] = {"state": "todo", "title": title(w["text"])}
            n_new += 1
        if valid_own:
            state["own_seen"] = max(w["id"] for w in valid_own)
        report.append(f"{n_new} پست جدید برای تعیین جفت | جایگزین‌شده (نسخه‌ی جدیدتر دارد): {len(skip)}")

    # --- اعمال قیمت‌ها: فقط قیمت‌های کمتر از مبدأ بالا می‌روند ---
    def note(key, sig):
        if MANUAL:
            return True
        if notified.get(key) == sig:
            return False
        notified[key] = sig
        return True

    edits, props, blocked, errs = [], [], [], []
    done = 0
    ts = now.timestamp()
    for key in sorted(pairs, key=int):
        p = pairs[key]
        if p.get("state") != "approved":
            continue
        w = own_cur.get(key)
        if not w:
            continue
        sid, srec = newest_src(p, sup_dec)
        if not srec:
            continue
        n = len(p["src_p"])
        o = extract(w["text"])
        ol = values(o, p["basis"], n)
        sl = values(srec["ex"], p["basis"], n)
        link = f"https://t.me/{OWN}/{key}"
        if not ol or not sl:
            if note(key, "unreadable"):
                errs.append(f"❌ #{key} {p['title']}\nقیمت از متن پست یا مبدأ خوانده نشد\n{link}")
            continue
        kind = kind_of(w["text"])
        target, changed = plan(kind, ol, sl)
        p["own_p"], p["src_p"] = ol, sl
        if not changed:
            notified.pop(key, None)
            continue
        if p.get("ls") == target and ts - p.get("lt", 0) < 1800:
            continue
        rel = max((abs(t - a) / a for a, t in zip(ol, target) if a > 0 and t != a), default=0)
        if rel > MAX_CHANGE and key not in state["force"]:
            if note(key, f"big{target}"):
                blocked.append(f"⛔ #{key} {p['title']}\nتغییر {rel * 100:.0f}٪ است و خودکار اعمال نمی‌شود.\n"
                               f"{fl(ol)} ← {fl(target)} (مبدأ: {fl(sl)})\n"
                               f"برای اعمال بنویس: تایید قیمت {key}\n{link}")
            continue
        new_pack = pack_price(o, target[0]) if p["basis"] == "unit" else None
        new_html, pack_left = apply_prices(w["html"], p["basis"], target, new_pack)
        valid = False
        if new_html:
            nt = BeautifulSoup(new_html, "html.parser").get_text()
            valid = values(extract(nt), p["basis"], n) == target
        if not valid:
            if note(key, f"nolocate{target}"):
                errs.append(f"❌ #{key} {p['title']}\nجای قیمت در متن پست پیدا نشد، دستی عوض کن: "
                            f"{fl(ol)} ← {fl(target)}\n{link}")
            continue
        extra = "\n⚠️ قیمت بسته/جین را دستی اصلاح کن" if pack_left else ""
        src_link = f"https://t.me/{SUP}/{sid}"
        can = (state["live"] and done < MAX_EDITS_PER_RUN
               and (state["budget"] is None or state["budget"] > 0))
        if not can:
            if note(key, f"prop{target}"):
                props.append(f"🔔 #{key} {p['title']}\n{fl(ol)} ← {fl(target)} (مبدأ: {fl(sl)})"
                             f"{extra}\nتو: {link}\nمبدأ: {src_link}")
            continue
        ok, err = edit_post(w, new_html)
        if ok:
            p["own_p"] = target
            p["ls"], p["lt"] = target, ts
            state["force"].pop(key, None)
            notified.pop(key, None)
            done += 1
            if state["budget"] is not None:
                state["budget"] -= 1
            if err != "nm":
                edits.append(f"✅ #{key} {p['title']}\n{fl(ol)} ← {fl(target)} (مبدأ: {fl(sl)})"
                             f"{extra}\n{link}")
        else:
            if note(key, f"err{target}{err}"):
                errs.append(f"❌ ویرایش #{key} {p['title']} انجام نشد: {err[:150]}\n{link}")
    if state["live"] and state["budget"] == 0:
        state["live"] = False
        state["budget"] = None
        acks.append("🔴 سهمیه‌ی ویرایش تمام شد و ویرایش خودکار خاموش شد.")

    # --- ارسال گزارش‌ها ---
    for a in acks:
        tg(a)
    for r in report:
        tg(r)
    if edits:
        send_long(f"✏️ قیمت در کانال عوض شد ({len(edits)})", edits)
    if props:
        send_long(f"🔔 تغییرهای پیشنهادی (ویرایش خودکار خاموش یا سهمیه تمام) ({len(props)})", props)
    if blocked:
        send_long(f"⛔ نیاز به تصمیم تو ({len(blocked)})", blocked)
    if errs:
        send_long(f"❌ مشکل ({len(errs)})", errs)

    # --- پیام‌های «جفت پیشنهادی» با دکمه ---
    if show_list:
        for k, p in pairs.items():
            if p.get("state") in WAITING:
                p["state"] = "todo"
                p["msg"] = None
    queue = sorted([k for k, p in pairs.items()
                    if p.get("state") in NEEDS and not p.get("msg")], key=int)
    sent_n = 0
    if queue and not state.get("intro"):
        tg(INTRO)
        state["intro"] = True
    for k in queue[:REVIEW_PER_RUN]:
        p = pairs[k]
        w = own_cur.get(k) or fetch_widget(OWN, int(k))
        if not w or not w["photos"]:
            p["state"] = "gone"
            continue
        hs = hash_posts([w]).get(w["id"]) or []
        cands = rank(hs, toks(w["text"]), nums(w["text"]), sup_dec) if hs else []
        p["title"] = title(w["text"])
        mid = tg_btn(review_text(k, w, cands, sup_dec), kb(k, bool(cands)))
        if mid is None:
            tg("ارسال پیام جفت‌یابی با مشکل روبه‌رو شد (احتمالاً محدودیت تلگرام). در اجرای بعدی ادامه می‌دهم.")
            break
        p["state"] = "review"
        p["cand"] = cands[0][3] if cands else None
        p["msg"] = mid
        msgmap[str(mid)] = k
        sent_n += 1
        time.sleep(1.2)
    rest = len([1 for k, p in pairs.items() if p.get("state") in NEEDS and not p.get("msg")])
    if sent_n and rest:
        tg(f"{rest} مورد دیگر در صف است و در اجراهای بعدی می‌آید.")
    if len(msgmap) > 1500:
        for old in sorted(msgmap, key=int)[:len(msgmap) - 1500]:
            del msgmap[old]

    if MANUAL and not (edits or props or blocked or errs or sent_n or report or acks):
        tg("اجرا کامل شد؛ تغییر یا موردی برای گزارش نبود.")


def main():
    raw0, state = load_state()
    try:
        run(state)
    except Exception as e:
        try:
            tg(f"❌ خطا در ربات: {type(e).__name__}: {str(e)[:300]}")
        except Exception:
            pass
        raise
    finally:
        save_state(raw0, state)


main()
