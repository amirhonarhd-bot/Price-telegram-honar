# ساخت محصول از پست‌های قبلی کانال، هر اجرا ۲۰ محصول
exec(open("shop_bot.py", encoding="utf-8").read().replace("\nmain()\n", "\n"))

with open(STATE, encoding="utf-8") as f:
    state = json.load(f)

posts, before = {}, None
while sum(1 for t, _ in posts.values() if parse(t)) < 300:
    more = read_page(before)
    if not more:
        break
    posts.update(more)
    before = min(more)

# پست‌های هم‌کد یک محصول می‌شوند؛ بدون کد فقط متن کاملاً یکسان ادغام می‌شود
groups, count = {}, 0
for i in sorted(posts, reverse=True):
    text, photos = posts[i]
    p = parse(text)
    if not p or i > state["last"] or count >= 300:
        continue
    count += 1
    key = (p["code"].translate(EN), p["name"], p["price"]) if p["code"] else text.strip()
    groups.setdefault(key, []).append((i, p, photos))

made, nocat = [], []
try:
    for group in groups.values():
        new = [g for g in group if str(g[0]) not in state["pairs"]]
        if not new:
            continue
        old = next((state["pairs"][str(g[0])] for g in group if str(g[0]) in state["pairs"]), None)
        if old:  # محصول ساخته شده: فقط عکس‌های بقیه پست‌ها اضافه می‌شود
            for i, p, photos in new:
                try:
                    for link in photos:
                        add_photo(old["id"], old["name"], link, 1)
                    state["pairs"][str(i)] = dict(old, price=p["price"])
                    save(state)
                except Exception as err:
                    print("photo error", i, err)
            continue
        if len(made) >= BATCH:
            continue
        post_id, p, _ = group[0]
        if not p["cat"]:
            nocat.append(post_id)
            continue
        photos = [link for g in reversed(group) for link in g[2]]
        try:
            create(state, post_id, p, photos)
        except Exception as err:
            print("create error", post_id, err)
            continue
        pair = state["pairs"][str(post_id)]
        for i, _, _ in group[1:]:
            state["pairs"][str(i)] = dict(pair)
        made.append(pair["id"])
        print(len(made), post_id, p["name"])
        save(state)
finally:
    state["announced"] = len(state["pending"])
    save(state)

left = sum(1 for g in groups.values() if g[0][1]["cat"] and not any(str(x[0]) in state["pairs"] for x in g))
if made:
    links = "\n".join(f"{SITE}/admin/product-v3/{i}/" for i in made)
    say(state, f"{len(made)} محصول ساخته شد. باقی‌مانده: {left}\n{links}\nبعد از بررسی: تایید همه")
if nocat:
    say(state, "بدون دسته‌بندی:\n" + "\n".join(f"https://t.me/{CHANNEL}/{i}" for i in nocat))
print("MADE:", len(made), "LEFT:", left)
