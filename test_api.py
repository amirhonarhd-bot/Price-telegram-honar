import os
import requests

HOST = "https://honaravval.ir"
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


def find_list(d):
    if isinstance(d, list) and d and isinstance(d[0], dict) and "id" in d[0]:
        return d
    if isinstance(d, dict):
        for v in d.values():
            r = find_list(v)
            if r is not None:
                return r
    return None


def main():
    out = []
    r = requests.get(HOST + "/api/v4/products/", headers=H,
                     params={"page_size": 100}, timeout=30)
    out.append(f"لیست محصولات: {r.status_code}")
    try:
        data = r.json()
    except Exception:
        out.append("پاسخ JSON نبود: " + r.text[:200])
        send("\n".join(out))
        return

    if isinstance(data, dict):
        out.append("کلیدهای اصلی: " + ", ".join(data.keys()))
        inner = data.get("data")
        if isinstance(inner, dict):
            for k, v in inner.items():
                if not isinstance(v, (list, dict)):
                    out.append(f"{k} = {str(v)[:50]}")
        for k, v in data.items():
            if k != "data" and not isinstance(v, (list, dict)):
                out.append(f"{k} = {str(v)[:50]}")

    items = find_list(data)
    if items is None:
        out.append("لیستی از محصولات پیدا نشد")
        out.append("شروع پاسخ: " + r.text[:300].replace("\n", " "))
        send("\n".join(out))
        return

    out.append(f"تعداد محصول در این صفحه: {len(items)}")
    out.append("فیلدهای هر محصول: " + ", ".join(list(items[0].keys())[:25]))
    for it in items[:3]:
        out.append(f"- {it.get('id')} | {str(it.get('name'))[:50]} | قیمت: {it.get('price')}")

    r2 = requests.get(HOST + "/api/v4/products/", headers=H,
                      params={"page": 2, "page_size": 100}, timeout=30)
    out.append(f"\nصفحه ۲: {r2.status_code}")
    try:
        items2 = find_list(r2.json())
        if items2:
            out.append(f"تعداد در صفحه ۲: {len(items2)}، اولین شناسه: {items2[0].get('id')}")
            out.append("(اگر با صفحه ۱ فرق دارد، صفحه‌بندی کار می‌کند)")
        else:
            out.append("صفحه ۲ لیست نداشت")
    except Exception:
        out.append("صفحه ۲ JSON نبود")

    send("نتیجه‌ی لیست محصولات:\n" + "\n".join(out))


main()
