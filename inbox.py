import json
import os
import re

import requests

OWN = "honaravval_gift"
BOT = os.environ["BOT_TOKEN"]
CHAT = str(os.environ["CHAT_ID"])
STATE_FILE = "bot_state.json"
INBOX_FILE = "inbox_state.json"
QUEUE_FILE = "bale_queue.json"
LINK_RE = re.compile(r"t\.me/(?:s/)?" + re.escape(OWN) + r"/(\d+)", re.I)


def tg(text):
    requests.post(
        f"https://api.telegram.org/bot{BOT}/sendMessage",
        data={"chat_id": CHAT, "text": text[:3500], "disable_web_page_preview": "true"},
        timeout=30,
    )


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except Exception:
        return default


def save(path, data):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(data, f, ensure_ascii=False)


def main():
    st = load(STATE_FILE, {})
    box = load(INBOX_FILE, {"last": 0})
    queue = [int(x) for x in load(QUEUE_FILE, [])]
    try:
        r = requests.get(
            f"https://api.telegram.org/bot{BOT}/getUpdates",
            params={"offset": int(st.get("offset", 0)), "timeout": 0,
                    "allowed_updates": json.dumps(["message", "callback_query"])},
            timeout=30,
        )
        updates = r.json().get("result", []) if r.status_code == 200 else []
    except Exception:
        return

    last = box.get("last", 0)
    found = []
    for u in updates:
        uid = u.get("update_id", 0)
        if uid <= last:
            continue
        last = max(last, uid)
        m = u.get("message") or {}
        if str((m.get("chat") or {}).get("id")) != CHAT:
            continue
        if m.get("reply_to_message"):
            continue
        text = m.get("text") or m.get("caption") or ""
        found += [int(x) for x in LINK_RE.findall(text)]
        for e in (m.get("entities") or []) + (m.get("caption_entities") or []):
            found += [int(x) for x in LINK_RE.findall(e.get("url") or "")]
        fo = m.get("forward_origin") or {}
        if (fo.get("type") == "channel"
                and ((fo.get("chat") or {}).get("username") or "").lower() == OWN
                and fo.get("message_id")):
            found.append(int(fo["message_id"]))
        fc = m.get("forward_from_chat") or {}
        if (fc.get("username") or "").lower() == OWN and m.get("forward_from_message_id"):
            found.append(int(m["forward_from_message_id"]))

    added = sorted(set(i for i in found if i not in queue))
    if added:
        queue = sorted(set(queue + added))[-3000:]
        save(QUEUE_FILE, queue)
        tg(f"📥 {len(added)} شماره پست در صف ارسال به بله قرار گرفت: "
           + " ".join(str(i) for i in added[:20])
           + "\nدر اجرای بعدی ربات بله (حداکثر ۱۰ تا ۲۰ دقیقه) در بله می‌رود. "
             "برای سریع‌تر شدن: Actions ← cross-post ← Run workflow.")
    if last != box.get("last", 0):
        box["last"] = last
        save(INBOX_FILE, box)


main()
