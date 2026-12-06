import os
import requests

TOKEN = os.environ.get("BALE_TOKEN", "")
CHAT = os.environ.get("BALE_CHAT") or "@honaravvall"
API = f"https://tapi.bale.ai/bot{TOKEN}/"


def tg(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000]},
        timeout=30,
    )


def main():
    if not TOKEN:
        tg("BALE_TOKEN در GitHub ثبت نشده است.")
        return
    out = []

    try:
        r = requests.get(API + "getMe", timeout=30)
        out.append(f"getMe: {r.status_code}")
        out.append(r.text[:200].replace("\n", " "))
    except Exception as e:
        out.append(f"getMe: خطا ({type(e).__name__})")

    ids = [CHAT]
    if CHAT.startswith("@"):
        ids.append(CHAT[1:])
    for cid in ids:
        try:
            r = requests.post(
                API + "sendMessage",
                json={"chat_id": cid, "text": "پیام آزمایشی ربات هنراول ✅"},
                timeout=30,
            )
            out.append(f"\nارسال به {cid}: {r.status_code}")
            out.append(r.text[:200].replace("\n", " "))
            if r.status_code == 200:
                break
        except Exception as e:
            out.append(f"\nارسال به {cid}: خطا ({type(e).__name__})")

    tg("نتیجه‌ی تست بله:\n" + "\n".join(out))


main()
