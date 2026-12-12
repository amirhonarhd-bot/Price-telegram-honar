import os
import re
import requests

TOKEN = os.environ.get("EITAA_TOKEN", "")
CHAT = (os.environ.get("EITAA_CHAT") or "").lstrip("@")
BASE = f"https://eitaayar.ir/api/{TOKEN}/"
HEADERS = {"User-Agent": "Mozilla/5.0"}


def tg(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000]},
        timeout=30,
    )


def short(r):
    return f"{r.status_code} " + r.text[:220].replace("\n", " ")


def main():
    out = []

    # ۱) ارسال متن و تست ویرایش
    mid = None
    try:
        r = requests.post(BASE + "sendMessage", timeout=40,
                          data={"chat_id": CHAT, "text": "تست ویرایش: قیمت ۱۰۰,۰۰۰"})
        out.append("متن: " + short(r))
        try:
            mid = r.json()["result"]["message_id"]
        except Exception:
            mid = None
    except Exception as e:
        out.append(f"متن: خطا {type(e).__name__}")
    out.append("")

    if mid:
        for method, field in (("editMessageText", "text"), ("editMessage", "text")):
            try:
                r = requests.post(BASE + method, timeout=40, data={
                    "chat_id": CHAT, "message_id": mid, field: "تست ویرایش: قیمت ۱۲۰,۰۰۰"})
                out.append(f"{method}: " + short(r))
                if r.status_code == 200 and '"ok":true' in r.text.replace(" ", ""):
                    break
            except Exception as e:
                out.append(f"{method}: خطا {type(e).__name__}")
        out.append("")

    # ۲) ارسال عکس با کپشن (عکس آخرین پست کانال تلگرام تو)
    img = None
    try:
        html = requests.get("https://t.me/s/honaravval_gift", timeout=30, headers=HEADERS).text
        urls = re.findall(r"tgme_widget_message_photo_wrap[^>]*background-image:url\('([^']+)'\)", html)
        if urls:
            img = requests.get(urls[-1], timeout=60, headers=HEADERS).content
    except Exception as e:
        out.append(f"گرفتن عکس: خطا {type(e).__name__}")
    if not img:
        out.append("عکس از کانال تلگرام گرفته نشد.")
    else:
        for method in ("sendFile", "sendPhoto"):
            try:
                r = requests.post(BASE + method, timeout=90,
                                  data={"chat_id": CHAT, "caption": "تست ارسال عکس با متن ✅"},
                                  files={"file": ("photo.jpg", img)})
                out.append(f"{method}: " + short(r))
                if r.status_code == 200:
                    break
            except Exception as e:
                out.append(f"{method}: خطا {type(e).__name__}")

    tg("نتیجه‌ی تست ۲ ایتا:\n" + "\n".join(out))


main()
