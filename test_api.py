import os
import requests

HOST = "https://honaravval.ir"
URL = HOST + "/api/v4/products/43/"
KEY = os.environ.get("MIXIN_API_KEY", "")
BASE_H = {"Accept": "application/json", "User-Agent": "Mozilla/5.0"}


def send(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000]},
        timeout=30,
    )


def get(url, headers=None, params=None):
    h = dict(BASE_H)
    if headers:
        h.update(headers)
    return requests.get(url, headers=h, params=params, timeout=30)


def main():
    if not KEY:
        send("MIXIN_API_KEY در GitHub ثبت نشده است.")
        return
    out = []

    try:
        r = get(URL)
        out.append(f"بدون توکن: {r.status_code}")
        out.append("WWW-Authenticate: " + r.headers.get("WWW-Authenticate", "ندارد"))
        out.append("پاسخ: " + r.text[:200].replace("\n", " "))
    except Exception as e:
        out.append(f"بدون توکن: خطا {type(e).__name__}")

    tries = []
    for s in ["Bearer", "Token", "Api-Key", "ApiKey", "JWT", "Key", "Basic"]:
        tries.append((f"Authorization: {s}", {"Authorization": f"{s} {KEY}"}))
    for h in ["X-API-Key", "X-Api-Token", "X-Auth-Token", "X-Token", "Api-Key", "Token"]:
        tries.append((h, {h: KEY}))

    out.append("")
    ok = None
    for name, extra in tries:
        try:
            r = get(URL, headers=extra)
            out.append(f"{name}: {r.status_code}")
            if r.status_code == 200 and ok is None:
                ok = (name, r)
        except Exception as e:
            out.append(f"{name}: خطا {type(e).__name__}")

    out.append("")
    for q in ["token", "api_key", "key", "access_token"]:
        try:
            r = get(URL, params={q: KEY})
            out.append(f"?{q}=: {r.status_code}")
            if r.status_code == 200 and ok is None:
                ok = (f"?{q}=", r)
        except Exception as e:
            out.append(f"?{q}=: خطا {type(e).__name__}")

    out.append("")
    for p in ["/api/v4/", "/api/", "/api/docs/", "/api/schema/", "/swagger/",
              "/docs/", "/api/v4/docs/", "/openapi.json"]:
        try:
            r = get(HOST + p)
            ct = r.headers.get("Content-Type", "")[:25]
            out.append(f"{p}: {r.status_code} {ct}")
        except Exception as e:
            out.append(f"{p}: خطا {type(e).__name__}")

    if ok:
        name, r = ok
        out.append(f"\nروش موفق: {name}")
        try:
            data = r.json()
            for k, v in data.items():
                if "price" in k.lower():
                    out.append(f"{k} = {str(v)[:60]}")
        except Exception:
            pass

    send("نتیجه‌ی تست:\n" + "\n".join(out))


main()
