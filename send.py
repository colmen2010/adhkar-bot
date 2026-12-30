#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""ينشر أذكار الصباح والمساء على تليجرام.

الاستخدام:
    python3 send.py --slot auto      # يختار الصباح أو المساء حسب توقيت القاهرة
    python3 send.py --slot morning
    python3 send.py --slot test      # رسالة تجربة قصيرة
    python3 send.py --slot auto --dry-run
"""
import argparse, json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, time as wall_time, timedelta
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "adhkar.json")
STATE = os.path.join(HERE, "adhkar_state.json")
AR_DIGITS = str.maketrans("0123456789", "٠١٢٣٤٥٦٧٨٩")


def ar(n):
    return str(n).translate(AR_DIGITS)


def load_state():
    """آخر يوم اتنشر فيه كل دور: {"morning": "2026-12-15", ...}"""
    try:
        with open(STATE, encoding="utf-8") as f:
            data = json.load(f)
        return data.get("last", {}) if isinstance(data, dict) else {}
    except Exception:
        return {}


def save_state(last):
    with open(STATE, "w", encoding="utf-8") as f:
        json.dump({"last": last}, f, ensure_ascii=False, sort_keys=True)
        f.write("\n")


def load_config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def targets(cfg):
    env = os.environ.get("TELEGRAM_CHAT_IDS", "").strip()
    if env:
        return [t.strip() for t in env.split(",") if t.strip()]
    return cfg.get("targets", [])


def build_messages(slot, max_chars, footer):
    header = "{} {}".format(slot.get("emoji", ""), slot["title"]).strip()
    blocks = ["• " + item for item in slot["items"]]
    parts, cur = [], ""
    for b in blocks:
        if cur and len(cur) + len(b) + 2 > max_chars:
            parts.append(cur)
            cur = b
        else:
            cur = cur + ("\n\n" if cur else "") + b
    parts.append(cur)
    if footer:
        if len(parts[-1]) + len(footer) + 2 <= max_chars:
            parts[-1] = parts[-1] + "\n\n" + footer
        else:
            parts.append(footer)
    if len(parts) == 1:
        return [header + "\n\n" + parts[0]]
    total = ar(len(parts))
    return [header + " (" + ar(i + 1) + "/" + total + ")\n\n" + p for i, p in enumerate(parts)]


def send(token, chat_id, text):
    url = "https://api.telegram.org/bot{}/sendMessage".format(token)
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
        "disable_notification": "false",
    }).encode()
    req = urllib.request.Request(url, data=data)
    with urllib.request.urlopen(req, timeout=30) as r:
        body = json.loads(r.read().decode())
    if not body.get("ok"):
        raise RuntimeError(body)
    return body["result"]["message_id"]


def send_photo(token, chat_id, photo_path, caption=""):
    """يبعت الصورة (sendPhoto) مع كابشن قصير، multipart من غير مكتبات زيادة."""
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


def image_path(cfg, slot=None):
    rel = (slot or {}).get("image") or cfg.get("image")
    if not rel:
        return None
    path = rel if os.path.isabs(rel) else os.path.join(HERE, rel)
    return path if os.path.exists(path) else None


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--slot", default="auto", choices=["auto", "morning", "evening", "test"])
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--force", action="store_true", help="ابعت حتى لو الدور اتنشر النهاردة")
    args = ap.parse_args()

    cfg = load_config()
    tz = ZoneInfo(cfg.get("timezone", "Africa/Cairo"))
    now = datetime.now(tz)
    today = now.date().isoformat()
    chat_ids = targets(cfg)
    if not chat_ids:
        print("مفيش chat id متسجل في adhkar.json، مفيش حاجة تتبعت. خروج عادي.")
        return

    layout = cfg.get("layout", "messages")
    if args.slot == "test":
        messages = [] if layout == "caption" else ["🔧 رسالة تجربة من بوت الأذكار. لو وصلتك هنا، كل حاجة متظبطة."]
        chosen = "test"
    else:
        if args.slot == "auto":
            slot = next((s for s in cfg["slots"] if now.hour == int(s["hour"])), None)
            if slot is None:
                print("مفيش دور دلوقتي (الساعة {} بتوقيت {}). خروج.".format(now.hour, cfg.get("timezone")))
                return
        else:
            slot = next((s for s in cfg["slots"] if s["id"] == args.slot), None)
            if slot is None:
                print("الدور {} مش موجود في الإعدادات. خروج.".format(args.slot))
                return
            scheduled_for = datetime.combine(
                now.date(),
                wall_time(int(slot["hour"]), int(slot.get("minute", 0))),
                tzinfo=tz,
            )
            late_by = now - scheduled_for
            if late_by.total_seconds() < 0:
                print("وقت دور {} لسه مجاش ({}:{} بتوقيت {}). خروج.".format(
                    slot["id"], int(slot["hour"]), str(int(slot.get("minute", 0))).zfill(2), cfg.get("timezone")
                ))
                return
            if late_by > timedelta(hours=3):
                print("الدور {} متأخر أكتر من 3 ساعات، تخطيت النشر.".format(slot["id"]))
                return
            if late_by > timedelta(0):
                print("تنبيه: دور {} متأخر {}، هينشر دلوقتي.".format(slot["id"], str(late_by).split(".")[0]))
        chosen = slot["id"]
        if layout == "caption":
            messages = []
        else:
            footer = "المصدر: " + cfg.get("source", "")
            messages = build_messages(slot, int(cfg.get("max_message_chars", 3500)), footer)

    img = image_path(cfg, slot if args.slot != "test" else None)
    if args.slot == "test":
        caption = "🔧 رسالة تجربة من بوت الأذكار"
    elif layout == "caption":
        caption = slot.get("caption") or slot["title"]
    else:
        caption = slot["title"]
    if img and len(caption) > 1024:
        sys.exit("الكابشن {} حرف، وتليجرام بيقبل ١٠٢٤ بالكتير".format(len(caption)))
    print("الدور: {} | الرسائل: {} | الأهداف: {} | صورة: {}".format(
        chosen, len(messages), chat_ids, os.path.basename(img) if img else "مفيش"))
    if args.dry_run:
        if img:
            print("\n===== كابشن الصورة ({} حرف) =====\n{}".format(len(caption), caption))
        for i, m in enumerate(messages, 1):
            print("\n===== رسالة {} ({} حرف) =====\n{}".format(i, len(m), m))
        return

    if chosen in ("morning", "evening") and not args.force:
        if load_state().get(chosen) == today:
            print("دور {} اتنشر النهاردة ({})، مش هبعت تاني".format(chosen, today))
            return

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit("مفيش TELEGRAM_BOT_TOKEN في البيئة")

    failed = []
    for chat_id in chat_ids:
        if img:
            try:
                pid = send_photo(token, chat_id, img, caption)
                print("تم صورة {} -> OK (id {})".format(chat_id, pid))
            except Exception as e:
                failed.append((chat_id, "صورة", str(e)))
                print("فشل صورة {}: {}".format(chat_id, e))
            time.sleep(1.5)
        for i, text in enumerate(messages):
            try:
                mid = send(token, chat_id, text)
                print("تم {} رسالة {} -> {} (id {})".format(chat_id, i + 1, "OK", mid))
            except Exception as e:
                failed.append((chat_id, i + 1, str(e)))
                print("فشل {} رسالة {}: {}".format(chat_id, i + 1, e))
            time.sleep(1.5)
    if failed:
        sys.exit("فيه {} رسالة فشلت".format(len(failed)))

    if chosen in ("morning", "evening"):
        last = load_state()
        last[chosen] = today
        save_state(last)
        print("اتسجل: {} {}".format(chosen, today))


if __name__ == "__main__":
    main()
