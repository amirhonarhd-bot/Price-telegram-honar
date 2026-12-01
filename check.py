import os
import re
import time
import requests
from datetime import datetime, timedelta, timezone
from bs4 import BeautifulSoup

OWN = "honaravval_gift"
SUP = "kadoland_box"

THIN = 0.05          # حاشیه‌ی کمتر از ۵٪ را «سود کم» حساب کن
MANUAL = os.environ.get("ALWAYS_SEND") == "1"
OWN_DAYS = 90 if MANUAL else 3     # اجرای دستی: ۹۰ روز، اجرای خودکار: ۳ روز
SUP_DAYS = 120                     # چند روز عقب‌تر از کادولند خوانده شود
OWN_PAGES = 100
SUP_PAGES = 200

# اگر ربات جفت‌سازی را اشتباه کرد، اینجا دستی درستش کن:
# {شماره پست تو: شماره پست کادولند}
OVERRIDES = {}
# شماره پست‌هایی از کانال خودت که نباید بررسی شوند، مثلاً {921, 922}
IGNORE = set()

HEADERS = {"User-Agent": "Mozilla/5.0"}
DIGITS = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")
PRICE_RE = re.compile(r"\d{1,3}(?:[/,٬]\d{3})+")
STOP = set("""
قیمت تومان ت بسته بستهبندی بندی عددی تایی عدد ابعاد سانتی سانتیمتر متر سانت
تعداد در هر و با از به برای کد جنس کیفیت عالی ثبت سفارش تماس جهت مدل رنگ
رنگبندی نوع ارتفاع طول عرض کارتن تککارتن موجود فروش عمده یک دو سه هزار
میلیون کانال آیدی شماره واتساپ تلگرام cm
""".split())
JOIN = [("هارد باکس", "هاردباکس"), ("پاپیون دار", "پاپیوندار"),
        ("تک سایز", "تکسایز"), ("درب طلقی", "دربطلقی"), ("در طلقی", "دربطلقی")]


def norm(t):
    t = t.translate(DIGITS)
    t = t.replace("ي", "ی").replace("ك", "ک").replace("\u200c", "").replace("_", " ")
    return t.lower()


def prices(t):
    return tuple(int(re.sub(r"[/,٬]", "", m)) for m in PRICE_RE.findall(norm(t)))


def clean(t):
    t = norm(t)
    t = PRICE_RE.sub(" ", t)
    t = re.sub(r"https?://\S+|@\w+|\b09\d{9}\b|\b\d{10,}\b", " ", t)
    for a, b in JOIN:
        t = t.replace(a, b)
    return t


def features(t):
    c = clean(t)
    words = frozenset(w for w in re.findall(r"[a-zآ-ی]+", c)
                      if len(w) > 1 and w not in STOP)
    nums = frozenset(re.findall(r"\d+", c))
    return words, nums


def score(f1, f2):
    w1, n1 = f1
    w2, n2 = f2
    if not w1 or not w2:
        return 0.0
    dice = 2 * len(w1 & w2) / (len(w1) + len(w2))
    if n1 and n2:
        num = len(n1 & n2) / min(len(n1), len(n2))
    else:
        num = 0.5
    return 0.65 * dice + 0.35 * num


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


def fetch_channel(channel, days, max_pages):
    cutoff = datetime.now(timezone.utc) - timedelta(days=days)
    posts = {}
    url = f"https://t.me/s/{channel}"
    for _ in range(max_pages):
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
                posts[pid] = {"date": dt, "text": tx.get_text()}
        if not ids:
            break
        if oldest and oldest < cutoff:
            break
        url = f"https://t.me/s/{channel}?before={min(ids)}"
        time.sleep(0.3)
    return posts


def send(text):
    requests.post(
        f"https://api.telegram.org/bot{os.environ['BOT_TOKEN']}/sendMessage",
        data={"chat_id": os.environ["CHAT_ID"], "text": text[:4000],
              "disable_web_page_preview": "true"},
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


def fmt(t):
    return " / ".join(f"{x:,}" for x in t)


def title_of(text):
    for l in text.split("\n"):
        if re.search(r"[آ-یa-zA-Z]", l):
            return l.strip()[:60]
    return "(بدون عنوان)"


def judge(own_pr, cands):
    rank = {"ok": 0, "thin": 1, "between": 2, "bad": 3}
    worst = "ok"
    for i, a in enumerate(own_pr):
        sv = []
        for c in cands:
            sp = c["prices"]
            if len(sp) == len(own_pr):
                sv.append(sp[i])
            elif i == 0:
                sv.append(sp[0])
        if not sv:
            continue
        lo, hi = min(sv), max(sv)
        if a <= lo:
            st = "bad"
        elif a <= lo * (1 + THIN):
            st = "thin"
        elif a <= hi:
            st = "between"
        else:
            st = "ok"
        if rank[st] > rank[worst]:
            worst = st
    return worst


def main():
    now = datetime.now(timezone.utc)
    own = fetch_channel(OWN, OWN_DAYS, OWN_PAGES)
    sup = fetch_channel(SUP, SUP_DAYS, SUP_PAGES)

    # گروه‌بندی پست‌های کادولند بر اساس متن؛ جدیدترین قیمت هر گروه
    sgroups = {}
    sup_key_of = {}
    for pid, p in sup.items():
        pr = prices(p["text"])
        if not pr:
            continue
        key = features(p["text"])
        if not key[0]:
            continue
        sup_key_of[pid] = key
        sgroups.setdefault(key, []).append((pid, p["date"], pr))
    sitems = []
    for key, lst in sgroups.items():
        lst.sort(key=lambda x: x[0], reverse=True)
        pid, dt, pr = lst[0]
        sitems.append((key, {"id": pid, "date": dt, "prices": pr}))
    sgroup_newest = {k: c for k, c in sitems}

    # پست‌های خودت: متن و قیمت یکسان = یک ردیف
    oitems = {}
    for pid, p in own.items():
        if pid in IGNORE:
            continue
        pr = prices(p["text"])
        if not pr:
            continue
        feat = features(p["text"])
        oitems.setdefault((feat, pr), []).append((pid, p["date"], p["text"]))

    bad, between, thin, unsure, nomatch = [], [], [], [], []
    ok_count = 0

    for (feat, pr), lst in oitems.items():
        lst.sort(key=lambda x: x[0], reverse=True)
        oid, odate, otext = lst[0]
        own_link = f"https://t.me/{OWN}/{oid}"
        if len(lst) > 1:
            own_link += f" ({len(lst)} پست مشابه)"
        title = title_of(otext)

        cands = []
        for i, _, _ in lst:
            if i in OVERRIDES and OVERRIDES[i] in sup_key_of:
                cands = [sgroup_newest[sup_key_of[OVERRIDES[i]]]]
                break

        level = "match"
        if not cands:
            scored = sorted(((score(feat, k), k, c) for k, c in sitems),
                            key=lambda x: x[0], reverse=True)
            if not scored:
                nomatch.append(f"❔ {title}\nتو: {own_link}")
                continue
            best = scored[0][0]
            if best < 0.35:
                nomatch.append(f"❔ {title}\nمعادلی در کادولند پیدا نشد\nتو: {own_link}")
                continue
            cands = [c for s, k, c in scored[:5] if s >= max(0.35, best - 0.07)]
            level = "match" if best >= 0.5 else "unsure"

        links = []
        for c in cands:
            days = (now - c["date"]).days
            links.append(f"کادولند: https://t.me/{SUP}/{c['id']} ({days} روز پیش)")
        sup_prices = " یا ".join(fmt(c["prices"]) for c in cands)
        body = (f"{title}\nقیمت تو: {fmt(pr)} | کادولند: {sup_prices}\n"
                f"تو: {own_link}\n" + "\n".join(links))

        if level == "unsure":
            unsure.append("❔ مطمئن نیستم جفتش درست است\n" + body)
            continue
        st = judge(pr, cands)
        if st == "bad":
            bad.append("⚠️ " + body)
        elif st == "between":
            between.append("🟠 چند قیمت کادولند دارد، قیمتت وسط آن‌هاست\n" + body)
        elif st == "thin":
            thin.append("🟡 " + body)
        else:
            ok_count += 1

    head = f"گزارش {OWN_DAYS} روز اخیر"
    sent = False
    if bad:
        send_long(f"⚠️ {head}: قیمت تو کمتر یا مساوی کادولند است ({len(bad)} مورد)", bad)
        sent = True
    if between and MANUAL:
        send_long(f"🟠 {head}: باید خودت چک کنی ({len(between)} مورد)", between)
        sent = True
    if thin:
        send_long(f"🟡 {head}: سود کمتر از {int(THIN * 100)}٪ ({len(thin)} مورد)", thin)
        sent = True
    if MANUAL:
        if unsure:
            send_long(f"❔ {head}: جفت‌سازی نامطمئن ({len(unsure)} مورد)", unsure)
        if nomatch:
            send_long(f"❔ {head}: بدون معادل در کادولند ({len(nomatch)} مورد)", nomatch)
        send(f"✅ {ok_count} محصول اوکی است (قیمت تو بالاتر از کادولند)."
             f"\nمحصولات بررسی‌شده: {len(oitems)}")
    elif not sent:
        print("همه چیز اوکی بود")

    print(len(own), "پست تو،", len(sup), "پست کادولند،", len(oitems), "محصول")


main()
