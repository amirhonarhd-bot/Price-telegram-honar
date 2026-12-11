import hashlib
import json
import os
import re
import time
import requests
from bs4 import BeautifulSoup

SRC = "honaravval_gift"
BALE_TOKEN = os.environ.get("BALE_TOKEN", "")
BALE_CHAT = os.environ.get("BALE_CHAT") or "@honaravval_gift"
BALE_API = f"https://tapi.bale.ai/bot{BALE_TOKEN}/"
RESEND_LAST = os.environ.get("RESEND_LAST") == "1"
STATE_FILE = "crosspost_state.json"
QUEUE_FILE = "bale_queue.json"
PAGES = 15            # چند صفحه از کانال برای تشخیص ویرایش (حدود ۳۰۰ پست)
QUEUE_PER_RUN = 15    # حداکثر پست از صف در هر اجرا

# ===== تنظیمات متن بله =====
# خالی = متن همان متن تلگرام است (فقط لینک و عبارت «کانال تلگرام» عوض می‌شود).
BALE_FOOTER = ""
OLD_MARKERS = ["ثبت سفارش", "استعلام موجودی"]
OLD_CONTACTS = ["amir_artlove", "09100773843", "t.me/honaravval_gift", "کانال تلگرام"]
REPLACE_BALE = [
    (f"https://t.me/{SRC}", f"https://ble.ir/{BALE_CHAT.lstrip('@')}"),
    ("کانال تلگرام", "کانال بله"),
]
# ===========================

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
                return r.text
        except Exception:
            pass
        time.sleep(2 * (i + 1))
    return None


def parse_widgets(html):
    soup = BeautifulSoup(html, "html.parser")
    out = []
    for m in soup.select("div.tgme_widget_message"):
        ref = m.get("data-post")
        if not ref:
            continue
        ids = {int(ref.split("/")[1])}
        photos = []
        for a in m.select("a.tgme_widget_message_photo_wrap"):
            mm = re.search(r"/(\d+)(?:\?|$)", a.get("href", ""))
            if mm:
                ids.add(int(mm.group(1)))
            u = re.search(r"url\('([^']+)'\)", a.get("style", ""))
            if u:
                photos.append(u.group(1))
        video = bool(m.select_one(
            ".tgme_widget_message_video_wrap, .tgme_widget_message_roundvideo_wrap, "
            "a.tgme_widget_message_video_player"))
        tx = m.select_one("div.tgme_widget_message_text")
        text = ""
        if tx:
            for br in tx.find_all("br"):
                br.replace_with("\n")
            text = tx.get_text().strip()
        out.append({"id": max(ids), "first": min(ids), "ids": sorted(ids),
                    "text": text, "photos": photos, "video": video})
    out.sort(key=lambda w: w["id"])
    return out


def fetch_widgets(pages):
    found = {}
    url = f"https://t.me/s/{SRC}"
    for _ in range(pages):
        html = get(url)
        if not html:
            break
        ws = parse_widgets(html)
        if not ws:
            break
        for w in ws:
            found[w["first"]] = w
        url = f"https://t.me/s/{SRC}?before={min(w['first'] for w in ws)}"
        time.sleep(0.3)
    return sorted(found.values(), key=lambda w: w["id"])


def fetch_widget(mid):
    html = get(f"https://t.me/s/{SRC}/{mid}")
    if not html:
        return None
    for w in parse_widgets(html):
        if w["id"] == mid or mid in w["ids"]:
            return w
    return None


def prices(t):
    t = t.translate(DIGITS)
    return [int(re.sub(r"[/,٬]", "", m)) for m in PRICE_RE.findall(t)]


def fp(p):
    return " / ".join(f"{x:,}" for x in p) if p else "—"


def has_old(line):
    n = line.translate(DIGITS).lower()
    return any(c.lower() in n for c in OLD_CONTACTS)


def adapt(text):
    if BALE_FOOTER.strip():
        lines = text.split("\n")
        for i, l in enumerate(lines):
            if any(m in l for m in OLD_MARKERS):
                lines = lines[:i]
                break
        lines = [l for l in lines if not has_old(l)]
        body = "\n".join(lines).strip()
        for a, b in REPLACE_BALE:
            body = body.replace(a, b)
        body = re.sub(r"\n{3,}", "\n\n", body).strip()
        return (body + "\n\n" + BALE_FOOTER).strip()
    out = text
    for a, b in REPLACE_BALE:
        out = out.replace(a, b)
    return out.strip()


def md5(t):
    return hashlib.md5(t.encode("utf-8")).hexdigest()


def bale(method, **kw):
    for _ in range(3):
        r = requests.post(BALE_API + method, timeout=90, **kw)
        if r.status_code == 429:
            try:
                wait = int(r.json().get("parameters", {}).get("retry_after", 5))
            except Exception:
                wait = 5
            time.sleep(min(wait, 30))
            continue
        if r.status_code != 200:
            raise RuntimeError(f"{method}: {r.status_code} {r.text[:150]}")
        return r.json()
    raise RuntimeError(f"{method}: محدودیت تعداد درخواست")


def msg_id(resp):
    return (resp.get("result") or {}).get("message_id")


def split_text(t, n=4000):
    parts = []
    while len(t) > n:
        cut = t.rfind("\n", 0, n)
        if cut < n // 2:
            cut = n
        parts.append(t[:cut])
        t = t[cut:].lstrip("\n")
    if t:
        parts.append(t)
    return parts


def post_to_bale(w):
    text = adapt(w["text"])
    photo_ids, text_ids = [], []
    caption_used = False
    for i, url in enumerate(w["photos"][:10]):
        img = requests.get(url, timeout=60, headers=HEADERS).content
        data = {"chat_id": BALE_CHAT}
        if i == 0 and text and len(text) <= 1000:
            data["caption"] = text
            caption_used = True
        r = bale("sendPhoto", data=data, files={"photo": ("photo.jpg", img)})
        photo_ids.append(msg_id(r))
        time.sleep(1.5)
    if text and not caption_used:
        for chunk in split_text(text):
            r = bale("sendMessage", json={"chat_id": BALE_CHAT, "text": chunk})
            text_ids.append(msg_id(r))
            time.sleep(1.5)
    return {"photo_ids": photo_ids, "text_ids": text_ids, "caption": caption_used,
            "hash": md5(text), "prices": prices(text)}


def edit_in_bale(entry, new_text):
    try:
        if entry.get("caption"):
            if len(new_text) > 1000:
                raise RuntimeError("متن جدید بیش از ۱۰۰۰ حرف است و در زیرنویس عکس جا نمی‌شود")
            bale("editMessageCaption", json={
                "chat_id": BALE_CHAT, "message_id": entry["photo_ids"][0],
                "caption": new_text})
        elif entry.get("text_ids"):
            chunks = split_text(new_text)
            if len(chunks) != len(entry["text_ids"]):
                raise RuntimeError("طول متن عوض شده و تعداد پیام‌ها فرق می‌کند")
            for mid, ch in zip(entry["text_ids"], chunks):
                bale("editMessageText", json={
                    "chat_id": BALE_CHAT, "message_id": mid, "text": ch})
                time.sleep(1.5)
        else:
            raise RuntimeError("پست در بله بدون متن بوده است")
    except RuntimeError as e:
        if "not modified" in str(e).lower():
            return
        raise


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(s):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1, sort_keys=True)


def load_queue():
    try:
        with open(QUEUE_FILE, encoding="utf-8") as f:
            return [int(x) for x in json.load(f)]
    except Exception:
        return []


def process_queue(state, store, by_any):
    """پست‌هایی که خودت برای بات فرستاده‌ای (لینک یا فوروارد) و هنوز در بله نیستند."""
    q = load_queue()
    done_set = set(state.setdefault("q_done", []))
    tries = state.setdefault("q_try", {})
    pend = sorted(i for i in set(q) if i not in done_set)[:QUEUE_PER_RUN]
    sent, errors, notes, missing = [], [], [], []
    if not pend:
        return sent, errors, notes, missing
    groups = {}
    for i in pend:
        w = by_any.get(i) or fetch_widget(i)
        if not w:
            tries[str(i)] = tries.get(str(i), 0) + 1
            if tries[str(i)] >= 3:
                done_set.add(i)
                missing.append(i)
            continue
        groups.setdefault(w["first"], (w, []))[1].append(i)
    for first in sorted(groups):
        w, ids = groups[first]
        key = str(first)
        link = f"https://t.me/{SRC}/{first}"
        if key in store:
            done_set.update(ids)
            notes.append(f"قبلاً در بله بوده و دوباره نفرستادم: {link}")
            continue
        if not w["text"] and not w["photos"]:
            done_set.update(ids)
            notes.append(f"متن و عکس نداشت و نفرستادم: {link}")
            continue
        try:
            info = post_to_bale(w)
        except Exception as e:
            errors.append(f"❌ {link}\n{str(e)[:200]}")
            break
        store[key] = info
        done_set.update(ids)
        sent.append(link)
        if w["video"]:
            notes.append(f"⚠️ این پست ویدیو دارد و ویدیو به بله نرفت: {link}")
    state["q_done"] = sorted(done_set)[-3000:]
    return sent, errors, notes, missing


def main():
    if not BALE_TOKEN:
        tg("BALE_TOKEN ثبت نشده است.")
        return
    if BALE_FOOTER.strip() and ("BALE_ID" in BALE_FOOTER or "شماره_تماس" in BALE_FOOTER):
        tg("ارسال به بله انجام نشد: متن BALE_FOOTER هنوز پر نشده است.")
        return

    widgets = fetch_widgets(PAGES)
    if not widgets:
        tg("ارسال به بله: خواندن کانال تلگرام ناموفق بود.")
        return

    state = load_state()
    store = state.setdefault("msgs", {})
    last = state.get("bale")
    top = widgets[-1]["id"]
    by_any = {i: w for w in widgets for i in w["ids"]}
    done, edits, errors, notes = [], [], [], []
    posted_now = set()

    # ۱) پست‌های جدید
    if last is None and not RESEND_LAST:
        state["bale"] = top
        tg("ارسال خودکار به بله فعال شد. از این به بعد فقط پست‌های جدید کانال می‌روند.")
    else:
        todo = [widgets[-1]] if RESEND_LAST else [w for w in widgets if w["id"] > last]
        for w in todo:
            key = str(w["first"])
            link = f"https://t.me/{SRC}/{w['first']}"
            if (key in store and not RESEND_LAST) or (not w["text"] and not w["photos"]):
                if not RESEND_LAST:
                    state["bale"] = max(state.get("bale") or 0, w["id"])
                continue
            try:
                info = post_to_bale(w)
            except Exception as e:
                errors.append(f"❌ {link}\n{str(e)[:200]}")
                break
            store[key] = info
            posted_now.add(key)
            done.append(link)
            if w["video"]:
                notes.append(f"⚠️ این پست ویدیو دارد و ویدیو به بله نرفت: {link}")
            if not RESEND_LAST:
                state["bale"] = max(state.get("bale") or 0, w["id"])

    # ۲) ویرایش پست‌های قبلی (تغییر قیمت و متن)
    for w in widgets:
        key = str(w["first"])
        entry = store.get(key)
        if not entry or key in posted_now:
            continue
        new_text = adapt(w["text"])
        h = md5(new_text)
        if h == entry.get("hash") or entry.get("failed") == h:
            continue
        link = f"https://t.me/{SRC}/{w['first']}"
        try:
            edit_in_bale(entry, new_text)
            old_p, new_p = entry.get("prices", []), prices(new_text)
            if old_p != new_p:
                edits.append(f"✏️ قیمت در بله عوض شد: {fp(old_p)} ← {fp(new_p)}\n{link}")
            else:
                edits.append(f"✏️ متن پست در بله ویرایش شد\n{link}")
            entry["hash"] = h
            entry["prices"] = new_p
            entry.pop("failed", None)
        except Exception as e:
            entry["failed"] = h
            errors.append(f"❌ ویرایش در بله انجام نشد، دستی اصلاح کن:\n{link}\n{str(e)[:150]}")

    # ۳) صف پست‌هایی که خودت فرستاده‌ای
    sent, qerr, qnotes, missing = process_queue(state, store, by_any)
    errors += qerr
    notes += qnotes

    if len(store) > 1500:
        for k in sorted(store, key=lambda x: int(x))[:len(store) - 1500]:
            del store[k]

    save_state(state)
    msgs = []
    if done:
        msgs.append(f"✅ {len(done)} پست جدید به بله رفت:\n" + "\n".join(done))
    if sent:
        msgs.append(f"📥 {len(sent)} پست از صف شما به بله رفت (آخر کانال بله):\n" + "\n".join(sent))
    if missing:
        msgs.append("این شماره‌ها در کانال پیدا نشدند: " + " ".join(str(i) for i in missing))
    msgs += edits + notes + errors
    if msgs:
        tg("\n\n".join(msgs))


if __name__ == "__main__":
    main()
