#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تذكير الصلاة على النبي كل ٣ ساعات على الجروب.

كل تذكير بيتبعت صورة واحدة (sendPhoto) والنص بتاعه هو الكابشن، والصور بتتبدل بالدور
والدور محفوظ في reminder_state.json عشان ميتكررش نفس الصورة ورا بعضها.

    python3 remind.py            # يبعت بس لو الساعة الحالية من مضاعفات every_hours
    python3 remind.py --force    # يبعت حالًا (للتجربة)
"""
import argparse, json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "reminder.json")
STATE = os.path.join(HERE, "reminder_state.json")


def load_config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def targets(cfg):
    env = os.environ.get("TELEGRAM_CHAT_IDS", "").strip()
    if env:
        return [t.strip() for t in env.split(",") if t.strip()]
    return cfg.get("targets", [])


def load_state():
    """{"next_index": صورة الدور الجاي, "last_slot": آخر ساعة اتبعت فيها}"""
    try:
        with open(STATE, encoding="utf-8") as f:
            d = json.load(f)
        return {"next_index": int(d.get("next_index", 0)), "last_slot": d.get("last_slot", "")}
    except Exception:
        return {"next_index": 0, "last_slot": ""}


def save_state(state):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump({"next_index": int(state.get("next_index", 0)),
                   "last_slot": state.get("last_slot", "")}, f, sort_keys=True)
        f.write("\n")


def send_message(token, chat_id, text):
    url = "https://api.telegram.org/bot{}/sendMessage".format(token)
    data = urllib.parse.urlencode({"chat_id": chat_id, "text": text, "disable_web_page_preview": "true"}).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=30) as r:
        body = json.loads(r.read().decode())
    if not body.get("ok"):
        raise RuntimeError(body)
    return body["result"]["message_id"]


def send_photo(token, chat_id, photo_path, caption=""):
    boundary = "----adhkarbot" + os.urandom(8).hex()
    body = bytearray()

    def field(name, value):
        body.extend(("--%s\r\nContent-Disposition: form-data; name=\"%s\"\r\n\r\n%s\r\n"
                     % (boundary, name, value)).encode("utf-8"))

    field("chat_id", str(chat_id))
    if caption:
        field("caption", caption)
    body.extend(("--%s\r\nContent-Disposition: form-data; name=\"photo\"; filename=\"%s\"\r\n"
                 "Content-Type: image/png\r\n\r\n" % (boundary, os.path.basename(photo_path))).encode("utf-8"))
    with open(photo_path, "rb") as f:
        body.extend(f.read())
    body.extend(("\r\n--%s--\r\n" % boundary).encode("utf-8"))

    url = "https://api.telegram.org/bot{}/sendPhoto".format(token)
    req = urllib.request.Request(url, data=bytes(body))
    req.add_header("Content-Type", "multipart/form-data; boundary=%s" % boundary)
    with urllib.request.urlopen(req, timeout=60) as r:
        res = json.loads(r.read().decode())
    if not res.get("ok"):
        raise RuntimeError(res)
    return res["result"]["message_id"]


def adhkar_run_state(repo, within_seconds=900):
    """حالة آخر تشغيل لوركفلو الأذكار: 'not-started' لو لسه مبدأش في الدقايق اللي فاتت."""
    url = "https://api.github.com/repos/{}/actions/workflows/adhkar.yml/runs?per_page=1".format(repo)
    req = urllib.request.Request(url)
    req.add_header("User-Agent", "adhkar-bot")
    req.add_header("Accept", "application/vnd.github+json")
    with urllib.request.urlopen(req, timeout=20) as r:
        runs = (json.loads(r.read().decode()) or {}).get("workflow_runs") or []
    if not runs:
        return "not-started"
    created = datetime.fromisoformat(runs[0]["created_at"].replace("Z", "+00:00"))
    if (datetime.now(timezone.utc) - created).total_seconds() > within_seconds:
        return "not-started"
    return runs[0].get("status")


def wait_for_adhkar(cfg):
    """لو إحنا في نفس ساعة الأذكار: نستنى تشغيل الأذكار يخلص عشان يبقى هو الأول."""
    deadline = time.time() + int(cfg.get("collision_wait_seconds", 420))
    repo = cfg.get("repo", "")
    while time.time() < deadline:
        try:
            state = adhkar_run_state(repo)
        except Exception as e:
            print("مش قادر أشوف تشغيل الأذكار ({}), هستنى شوية".format(e))
            state = "unknown"
        if state in ("completed", "not-started"):
            print("حالة الأذكار: {} — نكمل التذكير".format(state))
            return
        print("الأذكار لسه شغالة ({})، هستنى ١٥ ثانية".format(state))
        time.sleep(15)
    print("استنيت كتير، هبعت التذكير عشان ميفوتش")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="ابعت حالًا من غير ما تبص على الساعة")
    ap.add_argument("--dry-run", action="store_true", help="اطبع اللي هيتبعت من غير ما تبعت")
    args = ap.parse_args()

    cfg = load_config()
    tz = ZoneInfo(cfg.get("timezone", "Africa/Cairo"))
    now = datetime.now(tz)
    every = int(cfg.get("every_hours", 3))

    if not args.force:
        if now.hour % every != 0:
            print("الساعة {} مش من مضاعفات {}، مفيش تذكير دلوقتي".format(now.hour, every))
            return
        if now.hour in [int(h) for h in cfg.get("adhkar_hours", [])]:
            wait_for_adhkar(cfg)

    slot_key = "{}-{:02d}".format(now.date().isoformat(), now.hour)
    state = load_state()
    if not args.force and state.get("last_slot") == slot_key:
        print("دور {} اتنشر خلاص، مش هبعت تاني".format(slot_key))
        return

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit("مفيش TELEGRAM_BOT_TOKEN في البيئة")
    chat_ids = targets(cfg)
    if not chat_ids:
        print("مفيش chat id للتذكير، خروج عادي.")
        return

    use_images = bool(cfg.get("with_image", False))
    images = [p for p in cfg.get("images", []) if os.path.exists(os.path.join(HERE, p))] if use_images else []
    if use_images and len(images) != len(cfg.get("images", [])):
        print("تحذير: فيه صور في الإعدادات مش موجودة في الريبو")

    idx = state["next_index"] % len(images) if images else 0
    image = os.path.join(HERE, images[idx]) if images else None
    if image:
        print("الصورة دي الدور: {} ({}/{})".format(os.path.basename(image), idx + 1, len(images)))

    if args.dry_run:
        print("هيتبعت {} للـ{}: {}".format("صورة " + os.path.basename(image) if image else "نص بس", len(chat_ids), chat_ids))
        print(repr(cfg["text"]))
        return

    failed = 0
    for chat_id in chat_ids:
        try:
            if image:
                mid = send_photo(token, chat_id, image, cfg["text"])
                print("تم التذكير {} بصورة {} -> OK (id {})".format(chat_id, os.path.basename(image), mid))
            else:
                mid = send_message(token, chat_id, cfg["text"])
                print("تم التذكير {} نص بس -> OK (id {})".format(chat_id, mid))
        except Exception as e:
            failed += 1
            print("فشل التذكير {}: {}".format(chat_id, e))
        time.sleep(1.5)

    if failed:
        sys.exit("فشل {} إرسال".format(failed))

    nxt = (idx + 1) % len(images) if images else state["next_index"]
    save_state({"next_index": nxt, "last_slot": slot_key})
    print("اتسجل: {} | الدور الجاي: {}".format(slot_key, os.path.basename(images[nxt]) if images else "نص بس"))


if __name__ == "__main__":
    main()
