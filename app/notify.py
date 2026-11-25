"""Telling you about a deal: on Telegram (your own bot) and/or ntfy (an app that shows phone notifications), and in
the app's own list."""
import json
import urllib.parse
import urllib.request

import db


def _post(url, data, headers=None):
    req = urllib.request.Request(url, data=data, headers=headers or {})
    with urllib.request.urlopen(req, timeout=20) as r:
        return r.read()


def send(text, url="", image="", deal_id=None):
    """Send to every channel set up. Returns the errors (empty when all went)."""
    db.notice(text, url, deal_id)
    s = db.settings()
    errors = []
    tok, chat = (s.get("telegram_token") or "").strip(), (s.get("telegram_chat") or "").strip()
    if tok and chat:
        try:
            body = text + (f"\n{url}" if url else "")
            if image:
                data = urllib.parse.urlencode({"chat_id": chat, "photo": image, "caption": body[:1000]}).encode()
                try:
                    _post(f"https://api.telegram.org/bot{tok}/sendPhoto", data)
                except Exception:
                    image = ""
            if not image:
                data = urllib.parse.urlencode({"chat_id": chat, "text": body[:4000], "disable_web_page_preview": "false"}).encode()
                _post(f"https://api.telegram.org/bot{tok}/sendMessage", data)
        except Exception as e:
            errors.append(f"Telegram: {e}")
    nt = (s.get("ntfy_url") or "").strip()
    if nt:
        try:
            h = {"Title": "Sasta deal", "Tags": "moneybag"}
            if url:
                h["Click"] = url
            if image:
                h["Attach"] = image
            _post(nt, text.encode("utf-8"), {k: v.encode("latin-1", "replace").decode("latin-1") for k, v in h.items()})
        except Exception as e:
            errors.append(f"ntfy: {e}")
    return errors


def deal_text(d, why=""):
    price = f"₹{d['price']:,.0f}"
    was = f" (MRP ₹{d['mrp']:,.0f})" if d.get("mrp") else ""
    pct = f"{d['pct']}% off: " if d.get("pct") else ""
    low = " · lowest price seen" if d.get("usual") and d.get("low") and d["price"] <= d["low"] else ""
    return f"{pct}{d['title'][:140]}\n{price}{was} on {d.get('site_name') or d.get('site')}{low}" + (f"\n{why}" if why else "")
