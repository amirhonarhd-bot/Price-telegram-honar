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
EXTRA = 0.0               # حاشیه‌ی اضافه روی مبدأ هنگام بالا بردن قیمت (غیر بگ)، مثلاً 0.05
BAG_LOWER_TOO = False     # True: بگ‌های گران‌تر از مبدأ را هم پایین بیاور
MAX_CHANGE = 0.30
MAX_EDITS_PER_RUN = 25
TOL = 500
STRONG_P = 40
COLOR_OK = 18
NEAR = 6
MAYBE_P = 90
SUG_K = 3                 # تعداد پیشنهاد برای هر محصول بدون جفت
UNM_SHOW = 40             # حداکثر تعداد محصول بدون جفت در هر پیام
SUP_FAST_PAGES = 10
SUP_MAX_PAGES = 400
DAYS_MARGIN = 45
SUP_KEEP_DAYS = 260

HEADERS = {"User-Agent": "Mozilla/5.0"}
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
PERS = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
ARAB = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")
PRICE_RE = re.compile(r"\d{1,3}(?:[/,٬]\d{3})+")
NUM = "0-9۰-۹٠-٩"
TOK = re.compile(rf"[{NUM}]{{1,3}}(?:[/,٬][{NUM}]{{3}})+")
UNIT_W = ("هر عدد", "هر یک", "هر تک")
PACK_W = ("جین", "بسته", "پک", "کارتن")
TAGMAP = {"b": "b", "strong": "b", "i": "i", "em": "i", "u": "u", "s": "s",
          "del": "s", "strike": "s", "code": "code", "pre": "pre",
          "tg-spoiler": "tg-spoiler", "blockquote": "blockquote"}

HELP_UNM = (
    "راهنمای محصولات «جفت پیدا نشد»، برای هر مورد یکی از این‌ها را بنویس:\n\n"
    "1) اگر محصول در کادولند هست: «جفت 757 7011»\n"
    "عدد اول شماره‌ی پست تو و عدد دوم شماره‌ی پست کادولند است (عدد آخر لینک). "
    "اگر ربات پیشنهادی داده و درست است، همان «دستور» آماده را بفرست.\n\n"
    "2) اگر در کادولند نیست: «ندارد 757» یا چند شماره «ندارد 757 760» یا «ندارد همه». "
    "قیمت این محصول‌ها دستی می‌ماند.\n\n"
    "3) برای دیدن دوباره‌ی لیست: «لیست»\n\n"
    "پیدا کردن پست کادولند: در کانال کادولند روی ذره‌بین بزن، اسم محصول را بنویس، "
    "روی پست نگه دار و Copy Link را بزن.\n"
    "راهنمای شکل و رنگ: شکل زیر ۴۰ و رنگ زیر ۱۸ یعنی احتمالاً عکس یکی است."
)

HELP_ALL = (
    "دستورها:\n"
    "تایید همه | تایید 12 15  ← تأیید جفت‌های منتظر\n"
    "رد 12  ← رد یک جفت\n"
    "جفت 757 7011  ← معرفی جفت (پست تو، پست کادولند)\n"
    "ندارد 757 | ندارد همه  ← محصول در کادولند نیست\n"
    "لیست  ← دیدن دوباره‌ی لیست منتظر تأیید و بدون جفت\n"
    "روشن | روشن 5 | خاموش  ← ویرایش خودکار قیمت (با سهمیه یا بدون آن)\n"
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
    """یک پست مشخص را از کانال می‌گیرد (شماره‌ی عکس‌های آلبوم هم قبول است)."""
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
    toks, lines = [], [""]
    for pi, p in enumerate(parts):
        if pi % 2 == 1:
            continue
        pos = 0
        for si, seg in enumerate(p.split("\n")):
            if si > 0:
                lines.append("")
                pos += 1
            for m in TOK.finditer(seg):
                toks.append((len(lines) - 1, pi, pos + m.start(), pos + m.end(), m.group(0)))
            lines[-1] += seg
            pos += len(seg)
    return toks, lines


def apply_prices(html_text, basis, new_vals, new_pack=None):
    parts = re.split(r"(<[^>]+>)", html_text)
    toks, lines = find_tokens(parts)
    if not toks:
        return None, False
    by_line = {}
    for t in toks:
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
        if len(toks) != len(new_vals):
            return None, False
        targets = list(zip(toks, new_vals))
    else:
        targets = [(toks[0], new_vals[0])]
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
                th = np.asarray(im.resize((6, 6), Image.BILINEAR), dtype=np.int16).reshape(-1)
                return (ph, th)
        except Exception:
            pass
        time.sleep(1)
    return None


def enc(h):
    return [format(h[0], "064x"), h[1].astype(np.uint8).tobytes().hex()]


def dec(e):
    return (int(e[0], 16), np.frombuffer(bytes.fromhex(e[1]), dtype=np.uint8).astype(np.int16))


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
    return {"h": [dec(e) for e in v["h"]], "ex": v["ex"], "ti": v["ti"], "n": set(v["n"])}


def fetch_sup_post(mid, cache):
    """یک پست مشخص کادولند را می‌گیرد و در حافظه می‌گذارد."""
    w = fetch_widget(SUP, mid)
    if not w:
        return None
    ex = extract(w["text"])
    if not w["photos"] or not ex["all"]:
        return None
    hs = hash_posts([w]).get(w["id"])
    if not hs:
        return None
    cache[str(w["id"])] = {
        "d": (w["date"] or datetime.now(timezone.utc)).isoformat(), "ex": ex,
        "ti": title(w["text"]), "n": sorted(nums(w["text"])), "h": [enc(x) for x in hs]}
    return w["id"]


def find_match(oh, sup_dec):
    cands = []
    for sid, rec in sup_dec.items():
        bp = best_pair(oh, rec["h"])
        if bp and bp[0] <= MAYBE_P:
            cands.append((bp[0], bp[1], sid))
    cands.sort()
    conf = [c for c in cands if c[0] <= STRONG_P and c[1] <= COLOR_OK]
    if not conf:
        return None, (cands[0] if cands else None)
    best_p = min(c[0] for c in conf)
    near = [c for c in conf if c[0] <= best_p + NEAR]
    return (max(near, key=lambda c: c[2]), near), (cands[0] if cands else None)


def suggest(w, sup_dec, k=SUG_K):
    hs = hash_posts([w]).get(w["id"])
    if not hs:
        return []
    out = []
    for sid, rec in sup_dec.items():
        bp = best_pair(hs, rec["h"])
        if bp:
            out.append((bp[0], bp[1], sid))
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
            "sent": False}


# ---------- محصولات بدون جفت ----------
def unmatched_msgs(keys, pairs, own_cur, sup_dec):
    out = []
    for k in keys[:UNM_SHOW]:
        p = pairs[k]
        link = f"https://t.me/{OWN}/{k}"
        head_txt = f"#{k} | {p.get('title', '')} | قیمت تو: {p.get('price', '')}"
        w = own_cur.get(k) or fetch_widget(OWN, int(k))
        if not w or not w["photos"]:
            out.append(f"{head_txt}\nعکس این پست خوانده نشد.\n"
                       f"اگر در کادولند هست: جفت {k} شماره_پست_کادولند\n"
                       f"اگر نیست: ندارد {k}\n{link}")
            continue
        sug = suggest(w, sup_dec)
        lines = [head_txt]
        if not sug:
            lines.append("هیچ عکس نزدیکی در کادولند پیدا نشد.")
        else:
            if sug[0][0] > 70:
                lines.append("عکس شبیهی نیست؛ احتمالاً این محصول در کادولند نیست. نزدیک‌ترین‌ها:")
            else:
                lines.append("نزدیک‌ترین‌ها (اگر یکی درست است، دستورش را بفرست):")
            for d, c, sid in sug:
                ex = sup_dec[sid]["ex"]["all"][:3]
                lines.append(f"• مبدأ {sid} | قیمت {fl(ex)} | شکل {d} رنگ {c:.0f}\n"
                             f"  دستور: جفت {k} {sid}\n  https://t.me/{SUP}/{sid}")
        lines.append(f"اگر در کادولند نیست: ندارد {k}")
        lines.append(link)
        out.append("\n".join(lines))
    return out


# ---------- گزارش ----------
def build_report(pairs, own_cur, sup_dec):
    cnt = {}
    for p in pairs.values():
        cnt[p.get("state")] = cnt.get(p.get("state"), 0) + 1
    unm, low, odd, bas = [], [], [], []
    for k in sorted(pairs, key=int):
        p = pairs[k]
        link = f"https://t.me/{OWN}/{k}"
        if p.get("state") == "unmatched":
            unm.append(f"#{k} {p.get('title', '')} {p.get('price', '')}\n{link}")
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
                + f" | بدون جفت: {len(unm)} | مقایسه‌ی غیرقطعی: {len(bas)}")
    parts = [head_txt]
    for t, lst in (("🔻 قیمت کمتر از مبدأ", low), ("⚠️ مشکوک", odd),
                   ("❓ بدون جفت (برای دیدن پیشنهادها بنویس: لیست)", unm),
                   ("مقایسه‌ی غیرقطعی (عدد/جین)", bas)):
        if lst:
            parts.append(f"{t} ({len(lst)}):\n\n" + "\n\n".join(lst[:30]))
    return "\n\n".join(parts)


# ---------- دستورها ----------
def get_updates(offset):
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{BOT}/getUpdates",
            params={"offset": offset, "timeout": 0,
                    "allowed_updates": json.dumps(["message"])},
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
    if t.startswith("تایید"):
        return "approve", ("all" if "همه" in t else ns)
    if t.startswith("رد"):
        return "reject", ("all" if "همه" in t else ns)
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


def resolve_key(k, pairs, own_by_any):
    k = str(k)
    if k in pairs:
        return k
    w = own_by_any.get(k)
    if w and str(w["id"]) in pairs:
        return str(w["id"])
    return None


def main():
    now = datetime.now(timezone.utc)
    raw0, state = load_state()
    for k, v in (("offset", 0), ("live", False), ("budget", None), ("pairs", {}),
                 ("sup", {}), ("force", {}), ("notified", {})):
        state.setdefault(k, v)
    pairs, cache, notified = state["pairs"], state["sup"], state["notified"]
    first_run = "own_seen" not in state

    # --- خواندن کانال خودت ---
    def own_valid(w):
        return bool(w["photos"]) and bool(extract(w["text"])["all"])

    if first_run:
        stop = lambda f, ws: sum(1 for w in f.values() if own_valid(w)) >= COUNT + 10
    else:
        need = [int(k) for k, p in pairs.items()
                if p.get("state") in ("approved", "pending", "unmatched")]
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
        if rec and rec.get("h"):
            rec["ex"] = ex
            rec["ti"] = title(w["text"])
            rec["n"] = sorted(nums(w["text"]))
            if w["date"]:
                rec["d"] = w["date"].isoformat()
        else:
            new_list.append((w, ex))
    if new_list:
        hs = hash_posts([w for w, _ in new_list])
        for w, ex in new_list:
            h = hs.get(w["id"])
            if h:
                cache[str(w["id"])] = {"d": (w["date"] or now).isoformat(), "ex": ex,
                                       "ti": title(w["text"]), "n": sorted(nums(w["text"])),
                                       "h": [enc(x) for x in h]}
    limit = (now - timedelta(days=SUP_KEEP_DAYS)).isoformat()
    for k in [k for k, v in cache.items() if v.get("d", "") < limit]:
        del cache[k]
    sup_dec = {int(k): to_dec(v) for k, v in cache.items() if v.get("h")}

    own_cur = {str(w["id"]): w for w in own_raw.values()}
    own_by_any = {str(i): w for w in own_raw.values() for i in w["ids"]}
    acks = []
    show_list = False

    # --- دستورهای تو در تلگرام ---
    for u in get_updates(state["offset"]):
        state["offset"] = max(state["offset"], u["update_id"] + 1)
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != CHAT:
            continue
        cmd = parse_cmd(m.get("text") or "")
        if not cmd:
            continue
        act, arg = cmd
        if act in ("approve", "reject"):
            if arg == "all":
                keys = [k for k, p in pairs.items() if p.get("state") == "pending"]
            else:
                keys = [resolve_key(n, pairs, own_by_any) or str(n) for n in arg]
            okc, bad = 0, []
            for k in keys:
                p = pairs.get(k)
                if p and p.get("state") in ("pending", "approved", "rejected"):
                    p["state"] = "approved" if act == "approve" else "rejected"
                    okc += 1
                else:
                    bad.append(k)
            acks.append(("✅ تأیید شد: " if act == "approve" else "🚫 رد شد: ") + str(okc)
                        + (f"\nپیدا نشد: {' '.join(bad)}" if bad else ""))
        elif act == "nopair":
            if arg == "all":
                keys = [k for k, p in pairs.items() if p.get("state") == "unmatched"]
            else:
                keys = [resolve_key(n, pairs, own_by_any) or str(n) for n in arg]
            okc, bad = 0, []
            for k in keys:
                p = pairs.get(k)
                if p and p.get("state") in ("unmatched", "nopair"):
                    p["state"] = "nopair"
                    okc += 1
                else:
                    bad.append(k)
            acks.append(f"✅ {okc} محصول «بدون جفت» ثبت شد؛ قیمتشان دستی می‌ماند و دیگر گزارش نمی‌شوند."
                        + (f"\nپیدا نشد یا در وضعیت دیگری است: {' '.join(bad)}" if bad else ""))
        elif act == "pair":
            if len(arg) < 2:
                acks.append("فرمت درست: جفت شماره_پست_تو شماره_پست_کادولند\nمثال: جفت 757 7011")
                continue
            a, b = arg[0], arg[1]
            w = own_by_any.get(str(a)) or fetch_widget(OWN, a)
            if not w:
                acks.append(f"پست {a} در کانال تو پیدا نشد. شماره را دوباره چک کن.")
                continue
            own_cur[str(w["id"])] = w
            own_by_any[str(a)] = w
            srec, sid = cache.get(str(b)), b
            if not srec or not srec.get("h"):
                sid = fetch_sup_post(b, cache)
                srec = cache.get(str(sid)) if sid else None
                if srec:
                    sup_dec[int(sid)] = to_dec(srec)
            if not srec:
                acks.append(f"پست کادولند {b} پیدا نشد یا عکس یا قیمت ندارد. "
                            "شماره را دوباره چک کن (عدد آخر لینک پست).")
                continue
            p = make_pair(w, sid, srec, (0, 0), "approved")
            if not p:
                acks.append(f"جفت {a} ← {b}: قیمت دو پست قابل مقایسه نیست "
                            "(مثلاً یکی قیمت هر عدد دارد و دیگری فقط قیمت جین).")
                continue
            p["sent"] = True
            pairs[str(w["id"])] = p
            msg = (f"✅ جفت ثبت شد: #{w['id']} ← کادولند {sid}\n"
                   f"قیمت تو: {fl(p['own_p'])} | مبدأ: {fl(p['src_p'])}\n"
                   "(اگر قیمت تو کمتر از مبدأ باشد، ربات بالایش می‌برد. "
                   "برابر یا بالاتر باشد دست نمی‌زند.)")
            try:
                if any(s and (a_ / s > 2.5 or a_ / s < 0.4) for a_, s in zip(p["own_p"], p["src_p"])):
                    msg += "\n⚠️ نسبت قیمت‌ها غیرعادی است؛ مطمئنی همین جفت درست است؟"
            except Exception:
                pass
            acks.append(msg)
        elif act == "force":
            for n in arg:
                state["force"][str(n)] = True
            acks.append("اجازه‌ی عبور از محدودیت برای: " + " ".join(str(n) for n in arg))
        elif act == "on":
            state["live"] = True
            state["budget"] = arg
            acks.append("🟢 ویرایش خودکار روشن شد"
                        + (f" (فقط {arg} ویرایش)" if arg else ""))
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

    # --- جفت‌سازی پست‌های جدید ---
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
        auto_bags = n_pending = n_unmatched = 0
        for w in todo:
            key = str(w["id"])
            if w["id"] in skip:
                pairs[key] = {"state": "superseded", "sent": True}
                continue
            ti = title(w["text"])
            o = extract(w["text"])
            if not oh.get(w["id"]):
                pairs[key] = {"state": "unmatched", "title": ti, "price": fl(o["all"][:3]),
                              "sent": False}
                n_unmatched += 1
                continue
            found, nearest = find_match(oh[w["id"]], sup_dec)
            if not found:
                pairs[key] = {"state": "unmatched", "title": ti, "price": fl(o["all"][:3]),
                              "sent": False}
                n_unmatched += 1
                continue
            chosen, near = found
            sid = chosen[2]
            p = make_pair(w, sid, cache[str(sid)], (chosen[0], chosen[1]), "pending")
            if not p:
                pairs[key] = {"state": "unmatched", "title": ti, "price": fl(o["all"][:3]),
                              "sent": False}
                n_unmatched += 1
                continue
            j = jac(nums(w["text"]), sup_dec[sid]["n"])
            warn = "\n⚠️ اعداد متن (ابعاد و ...) فرق دارد" if j is not None and j < 0.34 else ""
            others = f"\n(نسخه‌های دیگر مبدأ: {len(near) - 1})" if len(near) > 1 else ""
            ratio = p["own_p"][0] / p["src_p"][0] if p["src_p"][0] else 0
            p["info"] = (f"#{key} | {ti}\nقیمت تو: {fl(p['own_p'])} | مبدأ: {fl(p['src_p'])}"
                         f" | نسبت {ratio:.2f}\nتو: https://t.me/{OWN}/{key}\n"
                         f"مبدأ: https://t.me/{SUP}/{sid}\n"
                         f"(شکل {chosen[0]} رنگ {chosen[1]:.0f}){warn}{others}")
            if kind_of(w["text"]) != "other" and j is not None and j >= 0.34:
                p["state"] = "approved"
                auto_bags += 1
            else:
                n_pending += 1
            pairs[key] = p
        if valid_own:
            state["own_seen"] = max(w["id"] for w in valid_own)
        report.append(f"بررسی {len(todo)} پست: بگ جفت‌شده‌ی خودکار {auto_bags} | "
                      f"منتظر تأیید شما {n_pending} | جفت پیدا نشد {n_unmatched} | "
                      f"جایگزین‌شده (نسخه‌ی جدیدتر دارد) {len(skip)}")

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
    show_all = MANUAL or show_list
    for a in acks:
        tg(a)
    for r in report:
        tg(r)
    pend = [(k, p) for k, p in pairs.items()
            if p.get("state") == "pending" and (not p.get("sent") or show_all)]
    if pend:
        send_long(f"🔶 جفت‌های منتظر تأیید ({len(pend)})",
                  [p["info"] for k, p in sorted(pend, key=lambda x: int(x[0]))])
        for k, p in pend:
            p["sent"] = True
        tg("برای تأیید بنویس:\nتایید همه\nیا: تایید 12 15\nبرای رد: رد 12\n"
           "اگر جفت اشتباه است و جفت درست را می‌دانی: جفت 12 7011\n"
           "اگر در کادولند نیست: ندارد 12\n(راهنمای کامل: راهنما)")
    unm_keys = sorted([k for k, p in pairs.items()
                       if p.get("state") == "unmatched" and (not p.get("sent") or show_all)],
                      key=int)
    if unm_keys:
        shown = unm_keys[:UNM_SHOW]
        send_long(f"❓ جفت پیدا نشد ({len(unm_keys)})",
                  unmatched_msgs(unm_keys, pairs, own_cur, sup_dec))
        for k in shown:
            pairs[k]["sent"] = True
        if len(unm_keys) > len(shown):
            tg(f"{len(unm_keys) - len(shown)} مورد دیگر هم هست. بعد از تعیین تکلیف این‌ها بنویس: لیست")
        tg(HELP_UNM)
    abag = [(k, p) for k, p in pairs.items()
            if p.get("state") == "approved" and not p.get("sent")]
    if abag:
        send_long(f"✅ جفت‌های خودکار بگ ({len(abag)}) (اگر جایی غلط است بنویس: رد شماره)",
                  [f"#{k} {p['title']} ← https://t.me/{SUP}/{p['src']}"
                   for k, p in sorted(abag, key=lambda x: int(x[0]))])
        for k, p in abag:
            p["sent"] = True
    if edits:
        send_long(f"✏️ قیمت در کانال عوض شد ({len(edits)})", edits)
    if props:
        send_long(f"🔔 تغییرهای پیشنهادی (ویرایش خودکار خاموش یا سهمیه تمام) ({len(props)})", props)
    if blocked:
        send_long(f"⛔ نیاز به تصمیم تو ({len(blocked)})", blocked)
    if errs:
        send_long(f"❌ مشکل ({len(errs)})", errs)
    if MANUAL and not (edits or props or blocked or errs or pend or unm_keys or report or acks):
        tg("اجرا کامل شد؛ تغییر یا موردی برای گزارش نبود.")

    save_state(raw0, state)


main()
