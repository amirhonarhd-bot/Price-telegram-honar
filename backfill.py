import os
import re
import time

src = open("cross_post.py", encoding="utf-8").read()
src = re.sub(r"\nmain\(\)\s*$", "\n", src)
ns = {"__name__": "cross_post_lib"}
exec(compile(src, "cross_post.py", "exec"), ns)

need = ["tg", "fetch_widgets", "post_to_bale", "load_state", "save_state",
        "SRC", "BALE_TOKEN", "BALE_FOOTER"]
missing = [n for n in need if n not in ns]
if missing:
    if "tg" in ns:
        ns["tg"]("cross_post.py نسخه‌ی قدیمی است و این‌ها را ندارد: " + ", ".join(missing))
    raise SystemExit("cross_post.py قدیمی است")

tg = ns["tg"]
fetch_widgets = ns["fetch_widgets"]
post_to_bale = ns["post_to_bale"]
load_state = ns["load_state"]
save_state = ns["save_state"]
BALE_TOKEN = ns["BALE_TOKEN"]
BALE_FOOTER = ns["BALE_FOOTER"]

try:
    COUNT = max(1, min(int(os.environ.get("COUNT") or 60), 150))
except ValueError:
    COUNT = 60
PAGES = COUNT // 10 + 4


def main():
    if not BALE_TOKEN:
        tg("BALE_TOKEN ثبت نشده است.")
        return
    if BALE_FOOTER.strip() and ("BALE_ID" in BALE_FOOTER or "شماره_تماس" in BALE_FOOTER):
        tg("ارسال به بله انجام نشد: متن BALE_FOOTER هنوز پر نشده است.")
        return

    widgets = fetch_widgets(PAGES)
    usable = [w for w in widgets if w["text"] or w["photos"]]
    if not usable:
        tg("ارسال به بله: خواندن کانال تلگرام ناموفق بود.")
        return
    chosen = usable[-COUNT:]
    if len(chosen) < COUNT:
        tg(f"فقط {len(chosen)} پست پیدا شد (خواسته بودی {COUNT}).")

    state = load_state()
    store = state.setdefault("msgs", {})
    tg(f"شروع ارسال {len(chosen)} پست به بله...")

    done, skipped, errors, notes = 0, 0, [], []
    for w in chosen:
        key = str(w["first"])
        link = f"https://t.me/{ns['SRC']}/{w['first']}"
        if key in store:
            skipped += 1
            continue
        try:
            info = post_to_bale(w)
        except Exception as e:
            errors.append(f"❌ {link}\n{str(e)[:200]}")
            break
        store[key] = info
        save_state(state)
        done += 1
        if w["video"]:
            notes.append(f"⚠️ ویدیو به بله نرفت: {link}")
        time.sleep(2)

    if not errors:
        state["bale"] = max(state.get("bale") or 0, widgets[-1]["id"])
        save_state(state)

    msg = f"✅ {done} پست به بله رفت."
    if skipped:
        msg += f"\n{skipped} پست قبلاً رفته بود و رد شد."
    if errors:
        msg += "\n\nکار نیمه‌کاره ماند. دوباره اجرا کن، از همان‌جا ادامه می‌دهد:\n" + "\n".join(errors)
    if notes:
        msg += "\n\n" + "\n".join(notes)
    tg(msg)


main()
