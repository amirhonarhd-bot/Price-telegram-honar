import json
import os
import re
import time

import requests


def tg(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:3500],
              "disable_web_page_preview": "true"},
        timeout=30,
    )


try:
    _src = open("cross_post.py", encoding="utf-8").read()
except Exception:
    _src = ""
if '__name__ == "__main__"' not in _src:
    tg("ارسال به ایتا انجام نشد: فایل cross_post.py نسخه‌ی قدیمی است "
       "(انتهای آن باید «if __name__ == \"__main__\":» داشته باشد). نسخه‌ی آخر را بچسبان.")
    raise SystemExit(1)

import cross_post as cp  # noqa: E402

TOKEN = os.environ.get("EITAA_TOKEN", "")
CHAT = (os.environ.get("EITAA_CHAT") or "").lstrip("@")
BASE = f"https://eitaayar.ir/api/{TOKEN}/"
RESEND_LAST = os.environ.get("RESEND_LAST") == "1"
STATE_FILE = "eitaa_state.json"
HEADERS = cp.HEADERS
SRC = cp.SRC

# تغییر متن برای ایتا
REPL = [
    (re.compile(r"@amir_artlove", re.I), "@Mr_honardoust"),
    (re.compile(r"https?://t\.me/honaravval_gift(?!/\d)", re.I), "https://eitaa.com/honaravval_gift"),
    (re.compile(r"\bt\.me/honaravval_gift(?!/\d)", re.I), "eitaa.com/honaravval_gift"),
    (re.compile("کانال تلگرام"), "کانال ایتا"),
]


def adapt(text):
    out = text
    for rx, rep in REPL:
        out = rx.sub(rep, out)
    return out.strip()


def title_of(text):
    for l in text.split("\n"):
        if re.search(r"[آ-یa-zA-Z]", l):
            return l.strip()[:50]
    return "(بدون عنوان)"


def mid_of(js):
    return (js.get("result") or {}).get("message_id")


def send_text(text):
    last = ""
    for _ in range(3):
        try:
            r = requests.post(BASE + "sendMessage", timeout=60,
                              data={"chat_id": CHAT, "text": text})
            js = r.json()
            if r.status_code == 200 and js.get("ok"):
                return js
            last = f"sendMessage: {r.status_code} {r.text[:150]}"
        except Exception as e:
            last = f"sendMessage: {type(e).__name__}"
        time.sleep(3)
    raise RuntimeError(last)


def send_photo(img, caption, st):
    tries = [("sendFile", "file"), ("sendPhoto", "photo")]
    pref = st["m"].get("photo")
    tries.sort(key=lambda t: t[0] != pref)
    last = ""
    for _ in range(2):
        for m, field in tries:
            data = {"chat_id": CHAT}
            if caption:
                data["caption"] = caption
            try:
                r = requests.post(BASE + m, data=data,
                                  files={field: ("photo.jpg", img)}, timeout=90)
                js = r.json()
                if r.status_code == 200 and js.get("ok"):
                    st["m"]["photo"] = m
                    return js
                last = f"{m}: {r.status_code} {r.text[:150]}"
            except Exception as e:
                last = f"{m}: {type(e).__name__}"
            time.sleep(1)
        time.sleep(3)
    raise RuntimeError(last)


def post_to_eitaa(w, st):
    st.setdefault("m", {})
    text = adapt(w["text"])
    photo_ids, text_ids = [], []
    caption_used = False
    for i, url in enumerate(w["photos"][:10]):
        img = requests.get(url, timeout=60, headers=HEADERS).content
        cap = None
        if i == 0 and text and len(text) <= 1000:
            cap = text
            caption_used = True
        js = send_photo(img, cap, st)
        photo_ids.append(mid_of(js))
        time.sleep(2)
    if text and not caption_used:
        for chunk in cp.split_text(text):
            js = send_text(chunk)
            text_ids.append(mid_of(js))
            time.sleep(2)
    return {"photo_ids": photo_ids, "text_ids": text_ids, "caption": caption_used,
            "hash": cp.md5(text), "prices": cp.prices(text)}


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(s):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1, sort_keys=True)


def send_long(header, items):
    chunk = header
    for it in items:
        if len(chunk) + len(it) + 2 > 3500:
            tg(chunk)
            chunk = "(ادامه)"
        chunk += "\n\n" + it
    if chunk.strip():
        tg(chunk)


def main():
    if not TOKEN or not CHAT:
        tg("EITAA_TOKEN یا EITAA_CHAT در GitHub ثبت نشده است.")
        return
    widgets = cp.fetch_widgets(cp.PAGES)
    if not widgets:
        tg("ارسال به ایتا: خواندن کانال تلگرام ناموفق بود.")
        return

    state = load_state()
    state.setdefault("m", {})
    store = state.setdefault("msgs", {})
    last = state.get("eitaa")
    top = widgets[-1]["id"]
    done, errors, notes = [], [], []
    posted_now = set()

    if last is None and not RESEND_LAST:
        state["eitaa"] = top
        save_state(state)
        tg("ارسال خودکار به ایتا فعال شد. از این به بعد فقط پست‌های جدید کانال می‌روند، "
           "پست‌های قبلی ارسال نمی‌شوند.")
        return

    # ۱) پست‌های جدید
    todo = [widgets[-1]] if RESEND_LAST else [w for w in widgets if w["id"] > last]
    for w in todo:
        key = str(w["first"])
        link = f"https://t.me/{SRC}/{w['first']}"
        if not w["text"] and not w["photos"]:
            if not RESEND_LAST:
                state["eitaa"] = max(state.get("eitaa") or 0, w["id"])
            continue
        if key in store and not RESEND_LAST:
            state["eitaa"] = max(state.get("eitaa") or 0, w["id"])
            continue
        try:
            info = post_to_eitaa(w, state)
        except Exception as e:
            errors.append(f"❌ {link}\n{str(e)[:200]}")
            break
        store[key] = info
        posted_now.add(key)
        done.append(link)
        if w["video"]:
            notes.append(f"⚠️ این پست ویدیو دارد و ویدیو به ایتا نرفت: {link}")
        if not RESEND_LAST:
            state["eitaa"] = max(state.get("eitaa") or 0, w["id"])

    # ۲) تغییر قیمت پست‌های قبلی: ایتایار ویرایش ندارد، پس فقط به تو خبر می‌دهد
    notices = []
    for w in widgets:
        key = str(w["first"])
        entry = store.get(key)
        if not entry or key in posted_now:
            continue
        new_text = adapt(w["text"])
        h = cp.md5(new_text)
        if h == entry.get("hash"):
            continue
        old_p, new_p = entry.get("prices", []), cp.prices(new_text)
        entry["hash"] = h
        entry["prices"] = new_p
        entry.pop("failed", None)
        if old_p != new_p:
            notices.append(f"{title_of(w['text'])}\n"
                           f"قیمت: {cp.fp(old_p)} ← {cp.fp(new_p)}\n"
                           f"پست تلگرام: https://t.me/{SRC}/{w['first']}")

    if len(store) > 1500:
        for k in sorted(store, key=lambda x: int(x))[:len(store) - 1500]:
            del store[k]
    save_state(state)

    if done:
        tg(f"✅ {len(done)} پست به ایتا رفت:\n" + "\n".join(done))
    if notices:
        send_long(f"✏️ این قیمت‌ها در تلگرام عوض شده‌اند ({len(notices)} مورد). "
                  "ایتایار ویرایش ندارد، پس در ایتا دستی عوضشان کن:", notices)
    if notes or errors:
        tg("\n\n".join(notes + errors))


if __name__ == "__main__":
    main()
