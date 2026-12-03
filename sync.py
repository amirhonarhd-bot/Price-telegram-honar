import json
import os
import re
import time
import requests
from datetime import datetime, timedelta, timezone
from difflib import SequenceMatcher
from bs4 import BeautifulSoup

OWN = "honaravval_gift"
HOST = "https://honaravval.ir"
BOT = os.environ["BOT_TOKEN"]
CHAT = str(os.environ["CHAT_ID"])
KEY = os.environ.get("MIXIN_API_KEY", "")
MANUAL = os.environ.get("MANUAL") == "1"

MARKUP_NUM, MARKUP_DEN = 13, 10   # قیمت سایت = قیمت کانال × ۱.۳
ROUND_TO = 1                      # برای گرد کردن به هزار تومان: 1000
TOLERANCE = 0.005                 # اختلاف کمتر از ۰.۵٪ پیشنهاد نمی‌شود؛ برای دقیق: 0
DAYS = 150
MAX_PAGES = 150
SIM = 0.85
STATE_FILE = "state.json"
PENDING_FILE = "pending.json"

# (شناسه محصول در سایت، شماره پست مرجع در کانال، کدام قیمت پست: 0 اولی، 1 دومی)
MAP = [
    (321, 909, 0),   # بگ مقوایی A3
    (322, 998, 1),   # بگ مقوایی A5 افقی (قیمت دوم = بسته ۱۲ تایی)
    (323, 999, 1),   # بگ مقوایی A4 (قیمت دوم = بسته ۱۲ تایی)
    (313, 944, 0),   # بگ بطری
    (316, 931, 0),   # جعبه ساعتی
    (315, 932, 0),   # جعبه دستبندی پاپیون صلیبی
    (140, 700, 0),   # جعبه دستبندی
    (262, 832, 0),   # آویز عروسکی
    (214, 746, 0),   # آویز کروسان
    (269, 801, 0),   # بگ چرمی طلاکوب A4
    (270, 798, 0),   # بگ چرمی طلاکوب A5
    (46, 839, 0),    # بگ مزونی
    (34, 549, 0),    # جعبه PVC گنبدی
    (274, 784, 0),   # تلمبه دستی
    (152, 642, 0),   # جعبه ۲ سایز
    (271, 794, 0),   # جعبه هاردباکس دو سایز
    (273, 788, 0),   # جعبه پول
    (157, 577, 0),   # جعبه ۱۰ سایز روبان صلیبی
    (110, 664, 0),   # مستر دماغ
    (209, 673, 0),   # بگ مقوایی عطری
    (260, 815, 0),   # سطل فلزی گلدانی
    (173, 344, 0),   # بگ طلقی دسته چرم سایز ۱
    (172, 346, 0),   # بگ طلقی دسته چرم سایز ۲
    (171, 348, 0),   # بگ طلقی دسته چرم سایز ۳
    (166, 361, 0),   # پوشال سفید
    (165, 362, 0),   # پوشال کرافت
    (164, 363, 0),   # پوشال صورتی
    (163, 364, 0),   # پوشال مشکی
    (161, 366, 0),   # پوشال رنگ جور
    (160, 367, 0),   # پوشال کرم
    (158, 369, 0),   # پوشال بنفش
    (167, 662, 0),   # پوشال لیزری
    (159, 368, 0),   # پوشال نوشته دار
    (169, 355, 0),   # روبان ساتن
]

H = {"Accept": "application/json", "User-Agent": "Mozilla/5.0",
     "Authorization": "Api-Key " + KEY}
HEADERS = {"User-Agent": "Mozilla/5.0"}
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
PRICE_RE = re.compile(r"\d{1,3}(?:[/,٬]\d{3})+")


def norm(t):
    t = t.translate(DIGITS)
    t = t.replace("ي", "ی").replace("ك", "ک").replace("\u200c", "")
    return t.lower()


def prices(t):
    return [int(re.sub(r"[/,٬]", "", m)) for m in PRICE_RE.findall(norm(t))]


def signature(t):
    t = norm(t).replace("_", " ")
    t = PRICE_RE.sub(" ", t)
    t = re.sub(r"https?://\S+|@\w+|\b09\d{9}\b", " ", t)
    return re.sub(r"\s+", " ", t).strip()


def first_tag(t):
    m = re.search(r"#[^\s#]+", t.translate(DIGITS))
    return m.group(0) if m else None


def new_price(ch):
    v = (ch * MARKUP_NUM * 2 + MARKUP_DEN) // (MARKUP_DEN * 2)
    if ROUND_TO > 1:
        v = ((v + ROUND_TO // 2) // ROUND_TO) * ROUND_TO
    return v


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


def fetch_channel():
    cutoff = datetime.now(timezone.utc) - timedelta(days=DAYS)
    posts = {}
    url = f"https://t.me/s/{OWN}"
    for _ in range(MAX_PAGES):
        html = get(url)
        if html is None:
            break
        soup = BeautifulSoup(html, "html.parser")
        ids, oldest = [], None
        for m in soup.select("div.tgme_widget_message"):
            ref = m.get("data-post")
            if not ref:
                continue
            pid = int(ref.split("/")[1])
            ids.append(pid)
            dt = None
            tm = m.select_one("a.tgme_widget_message_date time")
            if tm and tm.get("datetime"):
                try:
                    dt = datetime.fromisoformat(tm["datetime"])
                except ValueError:
                    dt = None
            if dt and (oldest is None or dt < oldest):
                oldest = dt
            tx = m.select_one("div.tgme_widget_message_text")
            if tx and dt and dt >= cutoff:
                for br in tx.find_all("br"):
                    br.replace_with("\n")
                posts[pid] = tx.get_text()
        if not ids:
            break
        if oldest and oldest < cutoff:
            break
        url = f"https://t.me/s/{OWN}?before={min(ids)}"
        time.sleep(0.3)
    return posts


def newest_version(ref_id, posts):
    ref = posts.get(ref_id)
    if ref is None:
        return None, None
    tag = first_tag(ref)
    sig = signature(ref)
    digits = re.findall(r"\d+", sig)
    for pid in sorted(posts, reverse=True):
        if pid <= ref_id:
            break
        t = posts[pid]
        if tag and first_tag(t) != tag:
            continue
        s = signature(t)
        if re.findall(r"\d+", s) != digits:
            continue
        if SequenceMatcher(None, sig, s).ratio() >= SIM:
            return pid, t
    return ref_id, ref


def find_list(d):
    if isinstance(d, list) and d and isinstance(d[0], dict) and "id" in d[0]:
        return d
    if isinstance(d, dict):
        for v in d.values():
            r = find_list(v)
            if r is not None:
                return r
    return None


def fetch_site():
    items = {}
    for page in range(1, 40):
        try:
            r = requests.get(HOST + "/api/v4/products/", headers=H,
                             params={"page": page, "page_size": 100}, timeout=30)
        except Exception:
            break
        if r.status_code != 200:
            break
        lst = find_list(r.json())
        if not lst:
            break
        new = [x for x in lst if x["id"] not in items]
        if not new:
            break
        for x in new:
            items[x["id"]] = x
        if len(lst) < 100:
            break
    return items


def patch_price(pid, price):
    h = dict(H)
    h["Content-Type"] = "application/json"
    url = f"{HOST}/api/v4/products/{pid}/"
    r = requests.patch(url, json={"price": int(price)}, headers=h, timeout=30)
    if r.status_code >= 300:
        raise RuntimeError(f"{r.status_code} {r.text[:120]}")
    g = requests.get(url, headers=H, timeout=30)
    got = (g.json().get("data") or {}).get("price")
    if got is None or int(float(got)) != int(price):
        raise RuntimeError(f"بعد از ثبت، قیمت سایت {got} است")


def send(text):
    requests.post(
        f"https://api.telegram.org/bot{BOT}/sendMessage",
        data={"chat_id": CHAT, "text": text[:4000], "disable_web_page_preview": "true"},
        timeout=30,
    )


def send_long(header, items):
    chunk = header
    for it in items:
        if len(chunk) + len(it) > 3500:
            send(chunk)
            chunk = "(ادامه)"
        chunk += "\n\n" + it
    if chunk.strip():
        send(chunk)


def get_updates(offset):
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{BOT}/getUpdates",
            params={"offset": offset, "timeout": 0,
                    "allowed_updates": json.dumps(["message"])},
            timeout=30,
        )
        return r.json().get("result", [])
    except Exception:
        return []


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False, indent=1, sort_keys=True)


def parse(text):
    t = text.translate(DIGITS).replace("ي", "ی").replace("ك", "ک")
    t = t.replace("\u200c", " ").replace("أ", "ا").replace("ئ", "ی").strip()
    if t.startswith("تایید"):
        act = "approve"
    elif t.startswith("رد"):
        act = "reject"
    else:
        return None
    if "همه" in t:
        return act, "all"
    return act, re.findall(r"\d+", t)


def fmt_item(t):
    pct = (t["new"] - t["old"]) / t["old"] * 100 if t["old"] else 0
    warn = []
    try:
        if t.get("compare") and t["new"] >= float(t["compare"]):
            warn.append(f"⚠️ قیمت قبل از تخفیف سایت ({int(float(t['compare'])):,}) کمتر یا برابر قیمت جدید است")
    except Exception:
        pass
    if abs(pct) > 50:
        warn.append("⚠️ تغییر بیش از ۵۰٪ است، دقیق نگاه کن")
    s = (f"🔸 {t['name']}\nکد {t['id']}\n"
         f"قیمت کانال: {t['ch']:,} ← قیمت جدید سایت: {t['new']:,}\n"
         f"قیمت فعلی سایت: {t['old']:,} ({pct:+.0f}٪)\n"
         f"پست: https://t.me/{OWN}/{t['post']}\n"
         f"محصول: {HOST}/admin/product-v3/{t['id']}/")
    if warn:
        s += "\n" + "\n".join(warn)
    return s


def main():
    posts = fetch_channel()
    site = fetch_site()
    if not posts:
        send("خواندن کانال ناموفق بود. این بار چیزی بررسی نشد.")
        return
    if not site:
        send("خواندن محصولات سایت ناموفق بود (توکن یا آدرس). این بار چیزی بررسی نشد.")
        return

    state = load(STATE_FILE, {"offset": 0, "rejected": {}})
    old_pending = load(PENDING_FILE, {})
    rejected = state.setdefault("rejected", {})

    # دستورهای تو در تلگرام
    approve, reject, results = set(), set(), []
    for u in get_updates(state.get("offset", 0)):
        state["offset"] = max(state.get("offset", 0), u["update_id"] + 1)
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != CHAT:
            continue
        c = parse(m.get("text") or "")
        if not c:
            continue
        act, arg = c
        codes = set(old_pending) if arg == "all" else set(arg)
        for code in codes:
            if code not in old_pending:
                results.append(f"کد {code} در لیست انتظار نیست")
            elif act == "approve":
                approve.add(code)
                reject.discard(code)
            else:
                reject.add(code)
                approve.discard(code)

    # قیمت درست هر محصول
    targets, problems, manual = {}, [], []
    for sid, ref, idx in MAP:
        s = site.get(sid)
        if not s:
            problems.append(f"محصول سایت {sid} پیدا نشد")
            continue
        name = str(s.get("name"))[:60]
        pid, text = newest_version(ref, posts)
        if pid is None:
            problems.append(f"{name} (کد {sid}): پست مرجع {ref} در کانال پیدا نشد")
            continue
        pr = prices(text)
        if idx >= len(pr):
            problems.append(f"{name} (کد {sid}): در پست {pid} قیمت شماره {idx + 1} نیست")
            continue
        try:
            old = int(float(s.get("price") or 0))
        except Exception:
            old = 0
        targets[str(sid)] = {
            "id": sid, "name": name, "old": old, "ch": pr[idx],
            "new": new_price(pr[idx]), "post": pid,
            "compare": s.get("compare_at_price"),
            "variants": bool(s.get("has_variants")),
        }

    # رد و تأیید
    for code in sorted(reject):
        it = old_pending[code]
        rejected[code] = it["new"]
        results.append(f"رد شد: {it['name']} (کد {code})")
    for code in sorted(approve):
        it = old_pending[code]
        fresh = targets.get(code)
        if not fresh or fresh["new"] != it["new"] or fresh["old"] != it["old"]:
            results.append(f"⚠️ کد {code}: از زمان پیشنهاد قیمت عوض شده، دوباره پیشنهاد می‌شود")
            continue
        if fresh["variants"]:
            results.append(f"⛔ کد {code}: محصول مدل‌دار است، دستی عوض کن")
            continue
        try:
            patch_price(int(code), it["new"])
            fresh["old"] = it["new"]
            results.append(f"✅ {it['name']}: {it['old']:,} ← {it['new']:,}")
        except Exception as e:
            results.append(f"❌ {it['name']} (کد {code}): {str(e)[:120]}")

    # لیست جدید انتظار
    pending = {}
    for code, t in targets.items():
        if t["variants"]:
            manual.append(t)
            continue
        if t["old"] and abs(t["new"] - t["old"]) / t["old"] < TOLERANCE:
            continue
        if t["old"] == t["new"] or rejected.get(code) == t["new"]:
            continue
        prev = old_pending.get(code)
        same = bool(prev and prev["new"] == t["new"] and prev["old"] == t["old"])
        t["announced"] = bool(same and prev.get("announced"))
        pending[code] = t

    if results:
        send_long("نتیجه:", results)

    to_send = [t for t in pending.values() if MANUAL or not t["announced"]]
    if to_send:
        send_long(f"پیشنهاد تغییر قیمت ({len(to_send)} مورد؛ کل در انتظار: {len(pending)})",
                  [fmt_item(t) for t in sorted(to_send, key=lambda x: x["id"])])
        send("برای تأیید بنویس:\nتایید همه\nیا: تایید 316 262\nبرای رد:\nرد 262\n\n"
             "بعد از نوشتن، حداکثر تا ۳ ساعت اعمال می‌شود (یا Run workflow را بزن).")
        for t in to_send:
            t["announced"] = True

    if MANUAL:
        if manual:
            send_long("محصولات مدل‌دار (دستی عوض کن):",
                      [f"{t['name']} (کد {t['id']})" for t in manual])
        if problems:
            send_long("مشکل در جدول جفت‌ها:", problems)
        send(f"محصولات جدول: {len(MAP)}\nبا قیمت درست: {len(targets) - len(pending) - len(manual)}\n"
             f"منتظر تأیید: {len(pending)}")

    save(STATE_FILE, state)
    save(PENDING_FILE, pending)


main()
