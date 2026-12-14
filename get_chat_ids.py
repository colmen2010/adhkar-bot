#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""يطبع chat id لكل شات شافه البوت، أو لأي @username تديه له.

    TELEGRAM_BOT_TOKEN=... python3 get_chat_ids.py
    TELEGRAM_BOT_TOKEN=... python3 get_chat_ids.py @BeoutQFree
"""
import json, os, sys, urllib.parse, urllib.request


def api(token, method, **params):
    url = "https://api.telegram.org/bot{}/{}".format(token, method)
    if params:
        url += "?" + urllib.parse.urlencode(params)
    with urllib.request.urlopen(url, timeout=30) as r:
        return json.loads(r.read().decode())


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN", "").strip()
    if not token:
        sys.exit("مفيش TELEGRAM_BOT_TOKEN في البيئة")
    me = api(token, "getMe")
    print("البوت:", me["result"].get("username"), "| id:", me["result"].get("id"))
    for target in sys.argv[1:]:
        res = api(token, "getChat", chat_id=target)
        if not res.get("ok"):
            print(target, "-> خطأ:", res.get("description"))
            continue
        c = res["result"]
        print("{} -> id={} | type={} | title={}".format(target, c.get("id"), c.get("type"), c.get("title") or c.get("username")))
    upd = api(token, "getUpdates", limit=100)
    seen = {}
    for u in upd.get("result", []):
        for key in ("message", "channel_post", "edited_message", "my_chat_member"):
            c = (u.get(key) or {}).get("chat")
            if c:
                seen[c["id"]] = c
    if not seen:
        print("\nمفيش تحديثات. اكتب أي رسالة في الجروب (أو بوست في القناة) والبوت أدمن، وشغّل الأمر تاني.")
    for cid, c in seen.items():
        print("chat_id={} | type={} | title={} | username={}".format(cid, c.get("type"), c.get("title"), c.get("username")))


if __name__ == "__main__":
    main()
