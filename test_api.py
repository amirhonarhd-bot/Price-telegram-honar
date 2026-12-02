import os
import requests

BASE = "https://honaravval.ir/api/v4/products/{}/"
PID = "43"
KEY = os.environ.get("MIXIN_API_KEY", "")


def send(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000]},
        timeout=30,
    )


TRIES = [
    ("Authorization: Bearer", {"Authorization": "Bearer " + KEY}),
    ("Authorization: Token", {"Authorization": "Token " + KEY}),
    ("Authorization: فقط توکن", {"Authorization": KEY}),
    ("X-API-Key", {"X-API-Key": KEY}),
    ("X-Api-Token", {"X-Api-Token": KEY}),
    ("api-key", {"api-key": KEY}),
    ("بدون احراز هویت", {}),
]


def main():
    if not KEY:
        send("MIXIN_API_KEY در GitHub ثبت نشده است.")
        return
    lines, good = [], None
    for name, extra in TRIES:
        h = {"Accept": "application/json", "User-Agent": "Mozilla/5.0"}
        h.update(extra)
        try:
            r = requests.get(BASE.format(PID), headers=h, timeout=30)
            lines.append(f"{name}: {r.status_code}")
            if r.status_code == 200 and good is None:
                good = (name, h, r)
        except Exception as e:
            lines.append(f"{name}: خطا ({type(e).__name__})")

    msg = "نتیجه‌ی تست:\n" + "\n".join(lines)
    if good:
        name, h, r = good
        msg += f"\n\nاولین روش موفق: {name}"
        try:
            data = r.json()
            if isinstance(data, dict):
                msg += "\n\nفیلدها: " + ", ".join(list(data.keys())[:60])
                for k, v in data.items():
                    if any(w in k.lower() for w in ("price", "cost", "sale")):
                        msg += f"\n{k} = {str(v)[:80]}"
        except Exception:
            msg += "\n(پاسخ JSON نبود)"
        try:
            o = requests.options(BASE.format(PID), headers=h, timeout=30)
            msg += f"\n\nمتدهای مجاز: {o.headers.get('Allow', 'نامشخص')}"
        except Exception:
            pass
    send(msg)


main()
