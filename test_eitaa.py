import os
import requests

TOKEN = os.environ.get("EITAA_TOKEN", "")
CHAT = (os.environ.get("EITAA_CHAT") or "").lstrip("@")
BASE = f"https://eitaayar.ir/api/{TOKEN}/"


def tg(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000]},
        timeout=30,
    )


def main():
    if not TOKEN or not CHAT:
        tg("EITAA_TOKEN یا EITAA_CHAT در GitHub ثبت نشده است.")
        return
    out = []
    try:
        r = requests.get(BASE + "getMe", timeout=40)
        out.append(f"getMe: {r.status_code}")
        out.append(r.text[:250].replace("\n", " "))
    except Exception as e:
        out.append(f"getMe: خطا ({type(e).__name__}) {str(e)[:120]}")
    out.append("")
    for cid in (CHAT, "@" + CHAT):
        try:
            r = requests.post(BASE + "sendMessage", timeout=40, data={
                "chat_id": cid, "text": "پیام آزمایشی ربات هنراول ✅"})
            out.append(f"sendMessage با {cid}: {r.status_code}")
            out.append(r.text[:250].replace("\n", " "))
            if r.status_code == 200:
                break
        except Exception as e:
            out.append(f"sendMessage با {cid}: خطا ({type(e).__name__}) {str(e)[:120]}")
        out.append("")
    tg("نتیجه‌ی تست ایتا:\n" + "\n".join(out))


main()
