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

EDIT_TRIES_CAP = [("editMessageCaption", "caption"), ("editMessageText", "text"),
                  ("editMessage", "text")]
EDIT_TRIES_TXT = [("editMessageText", "text"), ("editMessage", "text"),
                  ("editMessageCaption", "caption")]


def adapt(text):
    out = text
    for rx, rep in REPL:
        out = rx.sub(rep, out)
    return out.strip()


def mid_of(js):
    return (js.get("result") or {}).get("message_id")


def send_text(text):
    last = ""
    for _ in range(2):
        try:
            r = requests.post(BASE + "sendMessage", timeout=60,
                              data={"chat_id": CHAT, "text": text})
            js = r.json()
            if r.status_code == 200 and js.get("ok"):
                return js
            last = f"sendMessage: {r.status_code} {r.text[:150]}"
        except Exception as e:
            last = f"sendMessage: {type(e).__name__}"
        time.sleep(2)
    raise RuntimeError(last)


def send_photo(img, caption, st):
    tries = [("sendFile", "file"), ("sendPhoto", "photo")]
    pref = st["m"].get("photo")
    tries.sort(key=lambda t: t[0] != pref)
    last = ""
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
    raise RuntimeError(last)


def post_to_eitaa(w, st):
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


def edit_one(mid, new_text, tries, st):
    if not mid:
        raise RuntimeError("شماره‌ی پیام در ایتا ذخیره نشده است")
    pref = st["m"].get("edit")
    tries = sorted(tries, key=lambda t: t[0] != pref)
    last = ""
    for m, f in tries:
        try:
            r = requests.post(BASE + m, timeout=60,
                              data={"chat_id": CHAT, "message_id": mid, f: new_text})
            try:
                js = r.json()
            except Exception:
                js = {}
            if r.status_code == 200 and js.get("ok"):
                st["m"]["edit"] = m
                return
            if "not modified" in r.text.lower():
                return
            last = f"{m}: {r.status_code} {r.text[:150]}"
        except Exception as e:
            last = f"{m}: {type(e).__name__}"
        time.sleep(1)
    raise RuntimeError(last)


def edit_in_eitaa(entry, new_text, st):
    if entry.get("caption"):
        if len(new_text) > 1000:
            raise RuntimeError("متن جدید بیش از ۱۰۰۰ حرف است و در زیرنویس عکس جا نمی‌شود")
        edit_one(entry["photo_ids"][0], new_text, EDIT_TRIES_CAP, st)
    elif entry.get("text_ids"):
        chunks = cp.split_text(new_text)
        if len(chunks) != len(entry["text_ids"]):
            raise RuntimeError("طول متن عوض شده و تعداد پیام‌ها فرق می‌کند")
        for mid, ch in zip(entry["text_ids"], chunks):
            edit_one(mid, ch, EDIT_TRIES_TXT, st)
            time.sleep(2)
    else:
        raise RuntimeError("پست در ایتا بدون متن بوده است")


def load_state():
    try:
        with open(STATE_FILE, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return {}


def save_state(s):
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1, sort_keys=True)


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
    done, edits, errors, notes = [], [], [], []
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

    # ۲) ویرایش پست‌های قبلی (تغییر قیمت و متن)
    for w in widgets:
        key = str(w["first"])
        entry = store.get(key)
        if not entry or key in posted_now:
            continue
        new_text = adapt(w["text"])
        h = cp.md5(new_text)
        if h == entry.get("hash") or entry.get("failed") == h:
            continue
        link = f"https://t.me/{SRC}/{w['first']}"
        try:
            edit_in_eitaa(entry, new_text, state)
            old_p, new_p = entry.get("prices", []), cp.prices(new_text)
            if old_p != new_p:
                edits.append(f"✏️ قیمت در ایتا عوض شد: {cp.fp(old_p)} ← {cp.fp(new_p)}\n{link}")
            else:
                edits.append(f"✏️ متن پست در ایتا ویرایش شد\n{link}")
            entry["hash"] = h
            entry["prices"] = new_p
            entry.pop("failed", None)
        except Exception as e:
            entry["failed"] = h
            errors.append(f"❌ ویرایش در ایتا انجام نشد، دستی اصلاح کن:\n{link}\n{str(e)[:150]}")

    if len(store) > 1500:
        for k in sorted(store, key=lambda x: int(x))[:len(store) - 1500]:
            del store[k]
    save_state(state)

    msgs = []
    if done:
        msgs.append(f"✅ {len(done)} پست به ایتا رفت:\n" + "\n".join(done))
    msgs += edits + notes + errors
    if msgs:
        tg("\n\n".join(msgs))


main()
