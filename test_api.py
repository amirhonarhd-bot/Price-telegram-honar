import os
import requests

HOST = "https://honaravval.ir"
URL = HOST + "/api/v4/products/43/"
KEY = os.environ.get("MIXIN_API_KEY", "")
H = {
    "Accept": "application/json",
    "User-Agent": "Mozilla/5.0",
    "Authorization": "Api-Key " + KEY,
}


def send(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000]},
        timeout=30,
    )


def find_price(d):
    if isinstance(d, dict):
        v = d.get("price")
        if v is not None and not isinstance(v, (dict, list)):
            return v
        for x in d.values():
            p = find_price(x)
            if p is not None:
                return p
    elif isinstance(d, list):
        for x in d:
            p = find_price(x)
            if p is not None:
                return p
    return None


def main():
    if not KEY:
        send("MIXIN_API_KEY ثبت نشده است.")
        return
    out = []

    r = requests.get(URL, headers=H, timeout=30)
    out.append(f"خواندن: {r.status_code}")
    out.append("شروع پاسخ: " + r.text[:300].replace("\n", " "))
    try:
        data = r.json()
    except Exception:
        out.append("پاسخ JSON نبود")
        send("\n".join(out))
        return

    price = find_price(data)
    out.append(f"قیمت فعلی: {price!r}")
    if price is None:
        out.append("فیلد price پیدا نشد")
        send("\n".join(out))
        return

    h2 = dict(H)
    h2["Content-Type"] = "application/json"
    p = requests.patch(URL, json={"price": price}, headers=h2, timeout=30)
    out.append(f"نوشتن (همان قیمت): {p.status_code}")
    out.append("پاسخ: " + p.text[:300].replace("\n", " "))

    r2 = requests.get(URL, headers=H, timeout=30)
    try:
        out.append(f"قیمت بعد از نوشتن: {find_price(r2.json())!r}")
    except Exception:
        out.append("خواندن دوباره ناموفق")

    send("نتیجه‌ی تست نوشتن:\n" + "\n".join(out))


main()
