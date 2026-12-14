#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""تذكير الصلاة على النبي كل ٣ ساعات على الجروب.

    python3 remind.py            # يبعت بس لو الساعة الحالية من مضاعفات every_hours
    python3 remind.py --force    # يبعت حالًا (للتجربة)
"""
import argparse, json, os, sys, time, urllib.parse, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, "reminder.json")


def load_config():
    with open(CONFIG, encoding="utf-8") as f:
        return json.load(f)


def targets(cfg):
    env = os.environ.get("TELEGRAM_CHAT_IDS", "").strip()
    if env:
        return [t.strip() for t in env.split(",") if t.strip()]
    return cfg.get("targets", [])


def send(token, chat_id, text):
    url = "https://api.telegram.org/bot{}/sendMessage".format(token)
    data = urllib.parse.urlencode({
        "chat_id": chat_id,
        "text": text,
        "disable_web_page_preview": "true",
    }).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=data), timeout=30) as r:
        body = json.loads(r.read().decode())
    if not body.get("ok"):
        raise RuntimeError(body)
    return body["result"]["message_id"]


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
    print("استنيت كتير والأذكار مسيطرة، هبعت التذكير عشان ميفوتش")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--force", action="store_true", help="ابعت حالًا من غير ما تبص على الساعة")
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

    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit("مفيش TELEGRAM_BOT_TOKEN في البيئة")
    chat_ids = targets(cfg)
    if not chat_ids:
        print("مفيش chat id للتذكير، خروج عادي.")
        return

    failed = 0
    for chat_id in chat_ids:
        try:
            mid = send(token, chat_id, cfg["text"])
            print("تم التذكير {} -> OK (id {})".format(chat_id, mid))
        except Exception as e:
            failed += 1
            print("فشل التذكير {}: {}".format(chat_id, e))
        time.sleep(1.5)
    if failed:
        sys.exit("فشل {} إرسال".format(failed))


if __name__ == "__main__":
    main()
