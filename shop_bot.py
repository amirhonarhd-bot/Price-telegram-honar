import os, re, json, html, base64, urllib.request, urllib.error

SITE = "https://honaravval.ir"
CHANNEL = "honaravval_gift"
OWNER = "amir_artlove"          # فقط پیام‌های این آیدی پذیرفته می‌شود
STATE = "shop_state.json"
MARKUP, STOCK, BATCH = 1.3, 3, 1000
UA = {"User-Agent": "Mozilla/5.0"}
FA = str.maketrans("0123456789", "۰۱۲۳۴۵۶۷۸۹")
EN = str.maketrans("۰۱۲۳۴۵۶۷۸۹٠١٢٣٤٥٦٧٨٩", "01234567890123456789")

# کلمه داخل هشتگ یا عنوان -> شناسه دسته (ترتیب مهم است)
CATS = [("ادکلن", 16), ("عطر", 18), ("مزون", 19), ("نقلی", 17), ("a3", 14), ("a4", 9), ("a5", 15),
        ("جعبه", 11), ("باکس", 11), ("پوشال", 12), ("روبان", 12), ("بسته_بندی", 12),
        ("عروسک", 20), ("مذهب", 5), ("ملی", 7), ("بگ", 10), ("ساک", 10), ("فانتزی", 13), ("کادو", 13)]


def http(url, data=None, headers=UA, method=None):
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    return urllib.request.urlopen(req, timeout=60).read()


def api(path, body=None, method=None):
    h = dict(UA, Authorization="Api-Key " + os.environ["KEY"])
    data = None
    if body is not None:
        h["Content-Type"] = "application/json"
        data = json.dumps(body).encode()
    return json.loads(http(SITE + "/api/v4/" + path, data, h, method))


def tg(method, **params):
    url = "https://api.telegram.org/bot" + os.environ["TOKEN"] + "/" + method
    return json.loads(http(url, json.dumps(params).encode(),
                           {"Content-Type": "application/json"}))["result"]


def say(state, text):
    if state.get("chat"):
        tg("sendMessage", chat_id=state["chat"], text=text[:4000])
    else:
        print(text)


def save(state):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=1)


def read_page(before=None):
    url = "https://t.me/s/" + CHANNEL + (f"?before={before}" if before else "")
    page = http(url).decode()
    posts = {}
    for chunk in page.split(f'data-post="{CHANNEL}/')[1:]:
        pid = int(chunk.split('"')[0])
        m = re.search(r'js-message_text[^>]*>(.*?)</div>', chunk, re.S)
        text = ""
        if m:
            text = re.sub(r"<br\s*/?>", "\n", m.group(1))
            text = html.unescape(re.sub(r"<[^>]+>", "", text))
        photos = re.findall(r"tgme_widget_message_photo_wrap[^>]*?background-image:url\('([^']+)'\)", chunk)
        posts[pid] = (text, photos)
    return posts


def parse(text):
    t = text.translate(EN).replace("٫", ".").replace("٬", ",").replace("\u200c", " ")
    tag = re.search(r"#(\S+)", text)
    if not tag:
        return None
    title = tag.group(1).replace("_", " ").replace("\u200c", " ").strip()
    unit = group = None
    for line in t.split("\n"):
        m = re.search(r"([\d,]{4,})\s*تومان", line)
        if not m or "قیمت" not in line:
            continue
        value = int(m.group(1).replace(",", ""))
        if re.search(r"جین|بسته|پک", line):
            group = group or value
        else:
            unit = unit or value
    if not (unit or group):
        return None
    pack = None
    m = re.search(r"(\d+)\s*(?:عددی|تایی)", t) or re.search(r"بسته\s*بندی\D{0,10}?(\d+)", t)
    if m:
        pack = int(m.group(1))
    elif "جین" in t:
        pack = 12
    is_bag = "بگ" in title or "ساک" in title
    is_box = "جعبه" in title or "باکس" in title
    if is_bag and not pack:
        pack = 12
    if group:
        channel_price = group
    else:
        channel_price = unit * (pack or 1)

    def field(label):
        m = re.search(label + r"\s*:\s*(.+)", text)
        return m.group(1).strip() if m else ""

    code = field("کد محصول") or field("کد")
    name = title + (f" کد {code}" if code else "")
    if pack and pack > 1:
        name += f" - بسته {str(pack).translate(FA)} عددی"
    if is_box:
        name += " (عمده)"
    key = (tag.group(1) + " " + title).lower()
    cat = next((i for word, i in CATS if word in key), None)
    return {"title": title, "name": name, "code": code, "dims": field("ابعاد"),
            "material": field("جنس"), "pack": pack, "bag": is_bag, "cat": cat,
            "price": int(round(channel_price * MARKUP))}


def description(p):
    e = html.escape
    specs = [("کد", p["code"]), ("ابعاد", p["dims"]), ("جنس", p["material"]),
             ("بسته‌بندی", f"{p['pack']} عددی".translate(FA) if p["pack"] else "")]
    items = "".join(f"<li>{k}: {e(v)}</li>" for k, v in specs if v)
    if p["bag"]:
        uses = ["بسته‌بندی هدیه و محصولات فروشگاهی", "هدیه تولد و مناسبت‌ها", "فروشگاه‌های کادویی، پوشاک و عطرفروشی‌ها"]
    else:
        uses = ["بسته‌بندی و ارائه هدیه", "مناسبت‌ها", "فروشگاه‌های کادویی و لوازم فانتزی"]
    seo = f"{p['name']} از محصولات عمده هنراول است"
    if p["material"]:
        seo += f" که با جنس {p['material']} عرضه می‌شود"
    seo += (f". این محصول گزینه‌ای مناسب برای مغازه‌داران و فروشگاه‌های کادویی است. برای خرید عمده "
            f"{p['title']} و آگاهی از رنگ، طرح و موجودی، با پشتیبانی هنراول در ارتباط باشید.")
    channels = (f'<a href="https://t.me/{CHANNEL}">تلگرام</a>، <a href="https://ble.ir/{CHANNEL}">بله</a> '
                f'یا <a href="https://eitaa.com/{CHANNEL}">ایتا</a>')
    return (f'<div dir="rtl" style="text-align:right;line-height:2">'
            f'<p><strong>قیمت سایت ۳۰٪ بیشتر از قیمت کانال است. برای دیدن قیمت کانال و استعلام موجودی از پشتیبان، '
            f'عضو کانال {channels} شوید.</strong></p>'
            f'<p>تماس: <a href="tel:09339817665">۰۹۳۳۹۸۱۷۶۶۵</a></p>'
            f'<h2>مشخصات</h2><ul>{items}</ul>'
            f'<h2>کاربردها</h2><ul>{"".join(f"<li>{u}</li>" for u in uses)}</ul>'
            f'<h2>خرید عمده {e(p["title"])}</h2><p>{e(seo)}</p></div>')


def add_photo(product_id, name, link, index):
    img = http(link)
    info = {"product_id": product_id, "image_alt": name, "default": index == 0}
    up = api("product-images/upload-url/", {"content_type": "image/jpeg", "size": len(img)}, "POST")["data"]
    url = up["upload_url"]
    if url.startswith("/"):
        url = SITE + url
    http(url, img, dict(UA, **{"Content-Type": "image/jpeg"}), "PUT")
    api("product-images/upload-complete/", dict(info, key=up["key"]), "POST")


def create(state, post_id, p, photos):
    if not p["cat"]:
        say(state, f"دسته‌بندی پیدا نشد و ساخته نشد:\nhttps://t.me/{CHANNEL}/{post_id}")
        return
    body = {"name": p["name"], "description": description(p), "price": p["price"],
            "main_category_id": p["cat"], "available": True,
            "seo_title": f"خرید عمده {p['name']} | هنراول"[:120],
            "seo_description": f"خرید عمده {p['name']}. استعلام موجودی از پشتیبانی هنراول."[:300]}
    product_id = api("products/", body, "POST")["data"]["id"]
    state["pairs"][str(post_id)] = {"id": product_id, "price": p["price"], "name": p["name"]}
    state["pending"].append(product_id)
    save(state)
    try:
        api(f"products/{product_id}/", {"stock_type": "limited", "stock": STOCK}, "PATCH")
        for i, link in enumerate(photos):
            add_photo(product_id, p["name"], link, i)
    except Exception as err:
        say(state, f"محصول ساخته شد ولی عکس یا موجودی کامل نشد: {SITE}/admin/product-v3/{product_id}/\n{err}")


def commands(state):
    for u in tg("getUpdates", offset=state.get("offset", 0), timeout=0):
        state["offset"] = u["update_id"] + 1
        msg = u.get("message") or {}
        if msg.get("from", {}).get("username", "").lower() != OWNER:
            continue
        first = not state.get("chat")
        state["chat"] = msg["chat"]["id"]
        text = msg.get("text", "").translate(EN).replace("تأیید", "تایید").strip()
        m = re.fullmatch(r"(شارژ|بمونه|بماند)\s+(\d+)", text)
        if text == "تایید همه":
            done = 0
            for pid in list(state["pending"]):
                try:
                    api(f"products/{pid}/", {"available": True}, "PATCH")
                    state["pending"].remove(pid)
                    done += 1
                except urllib.error.HTTPError as err:
                    print(pid, err.code)
            state["announced"] = 0
            say(state, f"{done} محصول موجود شد.")
        elif m:
            pid = m.group(2)
            if m.group(1) == "شارژ":
                api(f"products/{pid}/", {"stock_type": "limited", "stock": STOCK}, "PATCH")
                state["low"].pop(pid, None)
                say(state, f"موجودی محصول {pid} دوباره {STOCK} شد.")
            else:
                say(state, f"موجودی محصول {pid} همون‌طور موند.")
        elif first or text == "/start":
            say(state, "ربات فروشگاه وصل شد. دستورها: تایید همه")


def price_changes(state):
    left = sorted((int(i) for i in state["pairs"]), reverse=True)
    while left:
        posts = read_page(left[0] + 1)
        for post_id in [i for i in left if i in posts]:
            p, pair = parse(posts[post_id][0]), state["pairs"][str(post_id)]
            if p and p["price"] != pair["price"]:
                api(f"products/{pair['id']}/", {"price": p["price"]}, "PATCH")
                say(state, f"قیمت {pair['name']}: {pair['price']:,} ← {p['price']:,}")
                pair["price"] = p["price"]
        lowest = min(posts) if posts else left[0]
        left = [i for i in left[1:] if i < lowest]


def stock_alerts(state):
    for pair in state["pairs"].values():
        pid = str(pair["id"])
        try:
            d = api(f"products/{pid}/")["data"]
        except urllib.error.HTTPError:
            continue
        stock = d.get("stock")
        if stock is None or stock >= STOCK:
            state["low"].pop(pid, None)
        elif state["low"].get(pid) != stock:
            say(state, f"موجودی «{pair['name']}» شده {stock}.\nبرای برگشت به {STOCK}: شارژ {pid}\nبرای موندن: بمونه {pid}")
            state["low"][pid] = stock


def main():
    state = {"pairs": {"1157": {"id": 364, "price": 967200, "name": "بگ سایز ادکلنی کد ۳۱۰۲ - بسته ۱۲ عددی"}}, "pending": [], "low": {}, "announced": 0}
    if os.path.exists(STATE):
        with open(STATE, encoding="utf-8") as f:
            state.update(json.load(f))
    latest = read_page()
    if not latest:
        raise SystemExit("کانال خوانده نشد")
    try:
        commands(state)
        if "last" not in state:
            state["last"] = max(latest)
            say(state, "آماده‌ام. از پست بعدی محصول می‌سازم.")
            return
        posts, oldest = dict(latest), min(latest)
        while oldest > state["last"] + 1:
            more = read_page(oldest)
            if not more:
                break
            posts.update(more)
            oldest = min(more)
        for post_id in sorted(i for i in posts if i > state["last"]):
            text, photos = posts[post_id]
            p = parse(text)
            if p:
                create(state, post_id, p, photos)
            state["last"] = post_id
            save(state)
        price_changes(state)
        stock_alerts(state)
        n = len(state["pending"])
        if n >= BATCH and n >= state["announced"] + BATCH:
            links = "\n".join(f"{SITE}/admin/product-v3/{i}/" for i in state["pending"][-BATCH:])
            say(state, f"{n} محصول منتظر تأیید است:\n{links}\nبعد از بررسی بنویس: تایید همه")
            state["announced"] = n
    finally:
        save(state)


main()
