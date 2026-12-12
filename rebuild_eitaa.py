import os
import time

import eitaa_post as ep

cp = ep.cp

try:
    COUNT = max(10, min(int(os.environ.get("COUNT") or 300), 600))
except ValueError:
    COUNT = 300
CONFIRM = os.environ.get("CONFIRM") == "1"
RESUME = os.environ.get("RESUME") == "1"


def main():
    if not ep.TOKEN or not ep.CHAT:
        ep.tg("EITAA_TOKEN یا EITAA_CHAT در GitHub ثبت نشده است.")
        return
    if not CONFIRM and not RESUME:
        ep.tg("بازسازی انجام نشد: تیک «کانال ایتا را خالی کرده‌ام» را نزده‌ای.")
        return

    widgets = cp.fetch_widgets(COUNT // 12 + 8)
    usable = [w for w in widgets if w["text"] or w["photos"]]
    if not usable:
        ep.tg("خواندن کانال تلگرام ناموفق بود.")
        return
    chosen = usable[-COUNT:]
    if len(chosen) < COUNT:
        ep.tg(f"فقط {len(chosen)} پست پیدا شد (خواسته بودی {COUNT}).")

    state = ep.load_state()
    state.setdefault("m", {})
    if not RESUME:
        state["msgs"] = {}
    state["eitaa"] = widgets[-1]["id"]
    ep.save_state(state)
    store = state.setdefault("msgs", {})
    ep.tg(f"شروع بازسازی کانال ایتا: {len(chosen)} پست از قدیمی به جدید...")

    done = skipped = 0
    errors, notes = [], []
    for w in chosen:
        key = str(w["first"])
        link = f"https://t.me/{ep.SRC}/{w['first']}"
        if key in store:
            skipped += 1
            continue
        try:
            info = ep.post_to_eitaa(w, state)
        except Exception as e:
            errors.append(f"❌ {link}\n{str(e)[:200]}")
            break
        store[key] = info
        ep.save_state(state)
        done += 1
        if w["video"]:
            notes.append(f"⚠️ ویدیو به ایتا نرفت: {link}")
        time.sleep(3)

    msg = f"✅ {done} پست به ایتا رفت."
    if skipped:
        msg += f"\n{skipped} پست قبلاً رفته بود و رد شد."
    if errors:
        msg += ("\n\nکار نیمه‌کاره ماند. بعد از رفع مشکل دوباره اجرا کن و این بار تیک «ادامه» را بزن:\n"
                + "\n".join(errors))
    if notes:
        msg += "\n\n" + "\n".join(notes)
    ep.tg(msg)


if __name__ == "__main__":
    main()
