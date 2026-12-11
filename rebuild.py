import os
import time

import cross_post as cp

try:
    COUNT = max(10, min(int(os.environ.get("COUNT") or 300), 600))
except ValueError:
    COUNT = 300
CONFIRM = os.environ.get("CONFIRM") == "1"
RESUME = os.environ.get("RESUME") == "1"


def main():
    if not cp.BALE_TOKEN:
        cp.tg("BALE_TOKEN ثبت نشده است.")
        return
    if not CONFIRM and not RESUME:
        cp.tg("بازسازی انجام نشد: تیک «کانال بله را خالی کرده‌ام» را نزده‌ای.")
        return

    widgets = cp.fetch_widgets(COUNT // 12 + 8)
    usable = [w for w in widgets if w["text"] or w["photos"]]
    if not usable:
        cp.tg("خواندن کانال تلگرام ناموفق بود.")
        return
    chosen = usable[-COUNT:]
    if len(chosen) < COUNT:
        cp.tg(f"فقط {len(chosen)} پست پیدا شد (خواسته بودی {COUNT}).")

    state = cp.load_state()
    if not RESUME:
        state["msgs"] = {}
    # از همین الان فقط پست‌های واقعاً جدید توسط ربات عادی ارسال شوند
    state["bale"] = widgets[-1]["id"]
    cp.save_state(state)
    store = state.setdefault("msgs", {})
    cp.tg(f"شروع بازسازی کانال بله: {len(chosen)} پست از قدیمی به جدید...")

    done = skipped = 0
    errors, notes = [], []
    for w in chosen:
        key = str(w["first"])
        link = f"https://t.me/{cp.SRC}/{w['first']}"
        if key in store:
            skipped += 1
            continue
        try:
            info = cp.post_to_bale(w)
        except Exception as e:
            errors.append(f"❌ {link}\n{str(e)[:200]}")
            break
        store[key] = info
        cp.save_state(state)
        done += 1
        if w["video"]:
            notes.append(f"⚠️ ویدیو به بله نرفت: {link}")
        time.sleep(2)

    msg = f"✅ {done} پست به بله رفت."
    if skipped:
        msg += f"\n{skipped} پست قبلاً رفته بود و رد شد."
    if errors:
        msg += ("\n\nکار نیمه‌کاره ماند. دوباره اجرا کن و این بار تیک «ادامه» را بزن:\n"
                + "\n".join(errors))
    if notes:
        msg += "\n\n" + "\n".join(notes)
    cp.tg(msg)


if __name__ == "__main__":
    main()
