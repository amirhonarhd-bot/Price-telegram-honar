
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

HEADERS = {"User-Agent": "Mozilla/5.0"}

DIGITS = str.maketrans(
    "۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩",
    "01234567890123456789"
)

# ===== تنظیمات متن بله =====

# فقط تغییر عبارت‌ها، بدون حذف اطلاعات محصول
REPLACE_BALE = [
    ("کانال تلگرام", "کانال بله"),
    ("کانال Telegram", "کانال بله"),
    ("t.me/honaravval_gift", "ble.ir/honaravval_gift"),
]

BALE_FOOTER = """📲 ثبت سفارش و استعلام موجودی:
@amir_artlove

☎️ تماس:
09100773843

🔗 کانال بله هنراول:
https://ble.ir/honaravval_gift"""

# ==============================================


def tg(text):
    try:
        requests.post(
            f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
            data={
                "chat_id": os.environ["CHAT_ID"],
                "text": text[:4000],
                "disable_web_page_preview": "true"
            },
            timeout=30
        )
    except Exception:
        pass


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
            ".tgme_widget_message_video_wrap, "
            ".tgme_widget_message_roundvideo_wrap, "
            "a.tgme_widget_message_video_player"
        ))

        tx = m.select_one("div.tgme_widget_message_text")
        text = ""

        if tx:
            for br in tx.find_all("br"):
                br.replace_with("\n")

            text = tx.get_text().strip()

        out.append({
            "id": max(ids),
            "first": min(ids),
            "text": text,
            "photos": photos,
            "video": video
        })

    out.sort(key=lambda w: w["id"])

    return out


def adapt(text):
    # حفظ کامل متن و مشخصات محصول
    body = text.strip()

    # جایگزینی نام کانال و لینک آن
    for old, new in REPLACE_BALE:
        body = body.replace(old, new)

    # اصلاح لینک‌های احتمالی تلگرام در متن
    body = body.replace(
        "https://t.me/honaravval_gift",
        "https://ble.ir/honaravval_gift"
    )

    body = re.sub(r"\n{3,}", "\n\n", body).strip()

    # افزودن اطلاعات تماس و کانال بله
    if BALE_FOOTER not in body:
        body = (body + "\n\n" + BALE_FOOTER).strip()

    return body


def bale(method, **kw):
    for attempt in range(3):
        r = requests.post(
            BALE_API + method,
            timeout=90,
            **kw
        )

        if r.status_code == 429:
            try:
                wait = int(
                    r.json().get("parameters", {}).get("retry_after", 5)
                )
            except Exception:
                wait = 5

            time.sleep(min(wait, 30))
            continue

        if r.status_code != 200:
            raise RuntimeError(
                f"{method}: {r.status_code} {r.text[:250]}"
            )

        result = r.json()

        if not result.get("ok", False):
            raise RuntimeError(
                f"{method}: {result}"
            )

        return result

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
        img_response = requests.get(
            url,
            timeout=60,
            headers=HEADERS
        )

        img_response.raise_for_status()

        img = img_response.content

        data = {
            "chat_id": BALE_CHAT
        }

        if i == 0 and text and len(text) <= 1000:
            data["caption"] = text
            caption_used = True

        bale(
            "sendPhoto",
            data=data,
            files={
                "photo": ("photo.jpg", img)
            }
        )

        time.sleep(1.5)

    if text and not caption_used:
        for chunk in split_text(text):
            bale(
                "sendMessage",
                json={
                    "chat_id": BALE_CHAT,
                    "text": chunk
                }
            )

            time.sleep(1.5)


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(s):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(
            s,
            f,
            indent=1,
            sort_keys=True,
            ensure_ascii=False
        )


def main():
    if not BALE_TOKEN:
        tg("❌ BALE_TOKEN ثبت نشده است.")
        return

    html = get(f"https://t.me/s/{SRC}")

    widgets = parse_widgets(html) if html else []

    if not widgets:
        tg("❌ خواندن کانال تلگرام ناموفق بود.")
        return

    state = load_state()

    last = state.get("bale")
    top = widgets[-1]["id"]

    if last is None and not RESEND_LAST:
        state["bale"] = top
        save_state(state)

        tg(
            "✅ ارسال خودکار به کانال بله فعال شد.\n"
            "از این به بعد فقط پست‌های جدید ارسال می‌شوند."
        )
        return

    todo = (
        [widgets[-1]]
        if RESEND_LAST
        else [w for w in widgets if w["id"] > last]
    )

    done = []
    errors = []
    notes = []

    for w in todo:
        link = f"https://t.me/{SRC}/{w['first']}"

        if not w["text"] and not w["photos"]:
            if not RESEND_LAST:
                state["bale"] = max(
                    state.get("bale") or 0,
                    w["id"]
                )

                save_state(state)

            continue

        try:
            post_to_bale(w)

        except Exception as e:
            errors.append(
                f"❌ {link}\n{str(e)[:250]}"
            )
            break

        done.append(link)

        if w["video"]:
            notes.append(
                f"⚠️ این پست ویدیو دارد؛ ویدیو منتقل نشد:\n{link}"
            )

        if not RESEND_LAST:
            state["bale"] = max(
                state.get("bale") or 0,
                w["id"]
            )

            save_state(state)

    msgs = []

    if done:
        msgs.append(
            f"✅ {len(done)} پست به کانال بله ارسال شد:\n"
            + "\n".join(done)
        )

    msgs += notes
    msgs += errors

    if msgs:
        tg("\n\n".join(msgs))


main()
