import json
import os
import re
import time
import requests
from bs4 import BeautifulSoup

SRC = "honaravval_gift"
BALE_TOKEN = os.environ.get("BALE_TOKEN", "")
BALE_CHAT = os.environ.get("BALE_CHAT") or "@honaravvall"
BALE_API = f"https://tapi.bale.ai/bot{BALE_TOKEN}/"
RESEND_LAST = os.environ.get("RESEND_LAST") == "1"
STATE_FILE = "crosspost_state.json"

# ===== تنظیمات متن بله: اینجا را ویرایش کن =====

# هر خطی که یکی از این عبارت‌ها را داشته باشد، و همه‌ی خط‌های بعدش، از پست حذف می‌شود
OLD_MARKERS = ["ثبت سفارش", "استعلام موجودی"]

# اگر این‌ها جای دیگری از متن بودند هم آن خط حذف می‌شود
# (عبارت «کانال تلگرام» عمداً از این لیست برداشته شده)
OLD_CONTACTS = ["amir_artlove", "09100773843", "t.me/honaravval_gift"]

# متنی که به آخر هر پست در بله اضافه می‌شود. جای BALE_ID و شماره_تماس را پر کن
BALE_FOOTER = """📲 ثبت سفارش و استعلام موجودی:
@amir_artlove

☎️ تماس:
09100773843

🔗 کانال بله هنراول:
https://ble.ir/honaravval_gift"""

# کلمه‌هایی که از بقیه‌ی متن حذف می‌شوند
REMOVE_WORDS = ["تلگرام"]
# ==============================================

HEADERS = {"User-Agent": "Mozilla/5.0"}
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")


def tg(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000],
              "disable_web_page_preview": "true"},
        timeout=30,
    )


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
        ids = [int(ref.split("/")[1])]
        photos = []
        for a in m.select("a.tgme_widget_message_photo_wrap"):
            mm = re.search(r"/(\d+)(?:\?|$)", a.get("href", ""))
            if mm:
                ids.append(int(mm.group(1)))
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
        out.append({"id": max(ids), "first": min(ids), "text": text,
                    "photos": photos, "video": video})
    out.sort(key=lambda w: w["id"])
    return out


def has_old(line):
    n = line.translate(DIGITS).lower()
    return any(c.lower() in n for c in OLD_CONTACTS)


def adapt(text):
    lines = text.split("\n")
    for i, l in enumerate(lines):
        if any(m in l for m in OLD_MARKERS):
            lines = lines[:i]
            break
    lines = [l for l in lines if not has_old(l)]
    body = "\n".join(lines).strip()
    for word in REMOVE_WORDS:
        body = body.replace(word, "")
    body = re.sub(r"[ \t]{2,}", " ", body)
    body = re.sub(r"\n{3,}", "\n\n", body).strip()
    return (body + "\n\n" + BALE_FOOTER).strip()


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
    caption_used = False
    for i, url in enumerate(w["photos"][:10]):
        img = requests.get(url, timeout=60, headers=HEADERS).content
        data = {"chat_id": BALE_CHAT}
        if i == 0 and text and len(text) <= 1000:
            data["caption"] = text
            caption_used = True
        bale("sendPhoto", data=data, files={"photo": ("photo.jpg", img)})
        time.sleep(1.5)
    if text and not caption_used:
        for chunk in split_text(text):
            bale("sendMessage", json={"chat_id": BALE_CHAT, "text": chunk})
            time.sleep(1.5)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(s):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, indent=1, sort_keys=True)


def main():
    if not BALE_TOKEN:
        tg("BALE_TOKEN ثبت نشده است.")
        return
    if "BALE_ID" in BALE_FOOTER or "شماره_تماس" in BALE_FOOTER:
        tg("ارسال به بله انجام نشد: متن BALE_FOOTER در cross_post.py هنوز پر نشده است.")
        return

    html = get(f"https://t.me/s/{SRC}")
    widgets = parse_widgets(html) if html else []
    if not widgets:
        tg("ارسال به بله: خواندن کانال تلگرام ناموفق بود.")
        return

    state = load_state()
    last = state.get("bale")
    top = widgets[-1]["id"]

    if last is None and not RESEND_LAST:
        state["bale"] = top
        save_state(state)
        tg("ارسال خودکار به بله فعال شد. از این به بعد فقط پست‌های جدید کانال می‌روند، "
           "پست‌های قبلی ارسال نمی‌شوند.")
        return

    todo = [widgets[-1]] if RESEND_LAST else [w for w in widgets if w["id"] > last]
    done, errors, notes = [], [], []
    for w in todo:
        link = f"https://t.me/{SRC}/{w['first']}"
        if not w["text"] and not w["photos"]:
            if not RESEND_LAST:
                state["bale"] = max(state.get("bale") or 0, w["id"])
            continue
        try:
            post_to_bale(w)
        except Exception as e:
            errors.append(f"❌ {link}\n{str(e)[:200]}")
            break
        done.append(link)
        if w["video"]:
            notes.append(f"⚠️ این پست ویدیو دارد و ویدیو به بله نرفت: {link}")
        if not RESEND_LAST:
            state["bale"] = max(state.get("bale") or 0, w["id"])

    save_state(state)
    msgs = []
    if done:
        msgs.append(f"✅ {len(done)} پست به بله رفت:\n" + "\n".join(done))
    msgs += notes + errors
    if msgs:
        tg("\n\n".join(msgs))


main()
