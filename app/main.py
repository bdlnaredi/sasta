"""Sasta: a self-hosted deal finder for Indian shopping sites. Serves the web app and its API; the hunter runs beside it."""
import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import db
import extract
import fetch
import hunter
import notify
import sites as S

VERSION = "1.0.0"
STATIC = os.path.join(os.path.dirname(os.path.abspath(__file__)), "static")
PORT = int(os.environ.get("PORT", "8787"))


def _hash(pw, salt):
    return hashlib.pbkdf2_hmac("sha256", pw.encode(), salt.encode(), 200000).hex()


def _secret():
    s = db.get("secret")
    if not s:
        s = secrets.token_hex(32)
        db.set_settings({"secret": s})
    return s


def _token():
    t = str(int(time.time()))
    return t + "." + hmac.new(_secret().encode(), t.encode(), "sha256").hexdigest()


def _valid(tok):
    try:
        t, sig = tok.split(".")
        good = hmac.new(_secret().encode(), t.encode(), "sha256").hexdigest()
        return hmac.compare_digest(sig, good) and float(t) >= float(db.get("pw_changed") or 0)
    except (ValueError, AttributeError):
        return False


def _num(v, default=None):
    try:
        return float(v) if v not in (None, "") else default
    except (TypeError, ValueError):
        return default


def deal_list(q):
    s = db.settings()
    min_pct = int(_num(q.get("min"), s["min_pct"]))
    where, args = ["hidden=0", "pct>=?"], [min_pct]
    if q.get("site"):
        where.append("site=?")
        args.append(q["site"])
    if q.get("saved") == "1":
        where.append("saved=1")
    words = [w for w in re.split(r"\s+", (q.get("q") or "").strip().lower()) if w]
    for w in words:
        where.append("LOWER(title) LIKE ?")
        args.append(f"%{w}%")
    if q.get("max_price"):
        where.append("price<=?")
        args.append(_num(q["max_price"], 1e12))
    if q.get("fresh") == "1":                        # still on sale: seen in the last hunt or feed read
        where.append("last_seen>?")
        args.append(time.time() - 2 * float(s["hunt_every"]) * 60 - 3600)
    order = {"pct": "pct DESC, last_seen DESC", "new": "first_seen DESC", "price": "price ASC",
             "low": "(price - COALESCE(low, price)) ASC, pct DESC"}.get(q.get("sort") or "new", "first_seen DESC")
    limit, offset = int(_num(q.get("limit"), 60)), int(_num(q.get("offset"), 0))
    with db.conn() as c:
        names = {r["id"]: r["name"] for r in c.execute("SELECT id, name FROM site")}
        names.update({f"feed:{r['id']}": r["name"] for r in c.execute("SELECT id, name FROM feed")})
        rows = db.rows(c, f"SELECT * FROM deal WHERE {' AND '.join(where)} ORDER BY {order} LIMIT ? OFFSET ?", args + [limit + 1, offset])
        counts = db.rows(c, f"SELECT site, COUNT(*) n FROM deal WHERE hidden=0 AND pct>=? GROUP BY site", (min_pct,))
    real_only = q.get("real") == "1"
    out = []
    for d in rows[:limit]:
        d["site_name"] = names.get(d["site"], d["site"])
        d["real"] = hunter.is_real(d)
        d["lowest"] = bool(d.get("low") and d["price"] <= d["low"] + 0.5 and d.get("usual"))
        if real_only and not d["real"]:
            continue
        out.append(d)
    return {"deals": out, "more": len(rows) > limit, "min": min_pct,
            "sites": sorted(({"id": r["site"], "name": names.get(r["site"], r["site"]), "n": r["n"]} for r in counts), key=lambda x: -x["n"])}


def history(key):
    with db.conn() as c:
        return [[round(r["t"]), r["price"]] for r in c.execute("SELECT t, price FROM price WHERE key=? ORDER BY t", (key,))]


class H(BaseHTTPRequestHandler):
    server_version = "Sasta"

    def log_message(self, *a):
        pass

    def send_json(self, obj, code=200):
        body = json.dumps(obj, ensure_ascii=False).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def body(self):
        n = int(self.headers.get("Content-Length") or 0)
        if n > 2_000_000:
            raise ValueError("too large")
        raw = self.rfile.read(n) if n else b""
        try:
            return json.loads(raw or b"{}")
        except ValueError:
            return {}

    def authed(self):
        ck = self.headers.get("Cookie") or ""
        m = re.search(r"(?:^|;\s*)sasta=([^;]+)", ck)
        return bool(m and _valid(m.group(1)))

    def set_cookie(self, tok, age=31536000):
        self.send_header("Set-Cookie", f"sasta={tok}; Path=/; Max-Age={age}; HttpOnly; SameSite=Lax")

    def do_GET(self):
        self.route("GET")

    def do_POST(self):
        self.route("POST")

    def route(self, method):
        u = urllib.parse.urlsplit(self.path)
        path, q = u.path, {k: v[-1] for k, v in urllib.parse.parse_qs(u.query).items()}
        try:
            if not path.startswith("/api/"):
                return self.static(path)
            if path == "/api/me":
                return self.send_json({"setup": bool(db.get("pw")), "logged": self.authed(), "version": VERSION})
            if path == "/api/setup" and method == "POST":
                if db.get("pw"):
                    return self.send_json({"error": "A password is already set."}, 400)
                pw = str(self.body().get("password") or "")
                if len(pw) < 6:
                    return self.send_json({"error": "Use at least 6 characters."}, 400)
                salt = secrets.token_hex(8)
                db.set_settings({"pw": _hash(pw, salt), "salt": salt, "pw_changed": time.time() - 1})
                return self.login_ok()
            if path == "/api/login" and method == "POST":
                time.sleep(0.4)
                pw = str(self.body().get("password") or "")
                if db.get("pw") and hmac.compare_digest(_hash(pw, db.get("salt") or ""), db.get("pw")):
                    return self.login_ok()
                return self.send_json({"error": "Wrong password."}, 401)
            if path == "/api/logout":
                self.send_response(200)
                self.set_cookie("x", 0)
                self.send_header("Content-Length", "2")
                self.end_headers()
                return self.wfile.write(b"{}")
            if not self.authed():
                return self.send_json({"error": "Please sign in."}, 401)
            r = self.api(method, path, q)
            if isinstance(r, tuple):
                return self.send_json(*r)
            return self.send_json(r)
        except fetch.FetchError as e:
            return self.send_json({"error": str(e)}, 502)
        except Exception as e:
            import traceback
            traceback.print_exc()
            return self.send_json({"error": f"Something went wrong: {e}"}, 500)

    def login_ok(self):
        body = b'{"ok":true}'
        self.send_response(200)
        self.set_cookie(_token())
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    # ---------------------------------------------------------------- the API
    def api(self, method, path, q):
        P = method == "POST"
        b = self.body() if P else {}
        m = lambda rx: re.match(rx + "$", path)

        if path == "/api/status":
            s = db.settings()
            with db.conn() as c:
                n = c.execute("SELECT COUNT(*) FROM deal WHERE hidden=0 AND pct>=?", (s["min_pct"],)).fetchone()[0]
                new = c.execute("SELECT COUNT(*) FROM deal WHERE hidden=0 AND pct>=? AND first_seen>?", (s["min_pct"], time.time() - 86400)).fetchone()[0]
                shops = c.execute("SELECT COUNT(*) FROM site WHERE enabled=1").fetchone()[0]
                bad = c.execute("SELECT COUNT(*) FROM site WHERE enabled=1 AND last_error<>''").fetchone()[0]
            st = dict(hunter.state)
            st["next_hunt"] = st["last_hunt"] + float(s["hunt_every"]) * 60 if not st["hunting"] else 0
            return {**st, "deals": n, "new_today": new, "shops": shops, "shops_failing": bad, "min_pct": s["min_pct"],
                    "wow_pct": s["wow_pct"], "notify": bool((s["telegram_token"] and s["telegram_chat"]) or s["ntfy_url"]), "version": VERSION}

        if path == "/api/deals":
            return deal_list(q)
        mm = m(r"/api/deals/(\d+)")
        if mm:
            with db.conn() as c:
                d = c.execute("SELECT * FROM deal WHERE id=?", (int(mm.group(1)),)).fetchone()
            if not d:
                return {"error": "Not found."}, 404
            d = dict(d)
            d["history"] = history(d["key"])
            d["real"] = hunter.is_real(d)
            return d
        mm = m(r"/api/deals/(\d+)/(hide|save|unsave)")
        if mm and P:
            col, val = {"hide": ("hidden", 1), "save": ("saved", 1), "unsave": ("saved", 0)}[mm.group(2)]
            with db._lock, db.conn() as c:
                c.execute(f"UPDATE deal SET {col}=? WHERE id=?", (val, int(mm.group(1))))
            return {"ok": True}

        if path == "/api/compare":
            qq = (q.get("q") or "").strip()
            if len(qq) < 2:
                return {"error": "Type what you're looking for."}, 400
            return hunter.compare(qq)

        if path == "/api/hunt/now" and P:
            if hunter.state["hunting"]:
                return {"ok": True, "already": True}
            hunter.run_hunt_now()
            return {"ok": True}
        if path == "/api/feeds/now" and P:
            threading.Thread(target=hunter.feeds, daemon=True).start()
            return {"ok": True}

        # watched products
        if path == "/api/watch":
            if P:
                url = (b.get("url") or "").strip()
                mu = re.search(r"https?://\S+", url)
                if not mu:
                    return {"error": "Paste the product's link (Share → Copy link in the shop's app)."}, 400
                url = mu.group(0)
                with db.conn() as c:
                    shops = db.rows(c, "SELECT * FROM site")
                with db._lock, db.conn() as c:
                    cur = c.execute("INSERT INTO watch (url, site, title, image, target, added) VALUES (?,?,?,?,?,?)",
                                    (url, S.site_for_url(url, shops), (b.get("title") or "").strip(), "", _num(b.get("target")), time.time()))
                    wid = cur.lastrowid
                    w = dict(c.execute("SELECT * FROM watch WHERE id=?", (wid,)).fetchone())
                p = hunter.check_watch(w)
                with db.conn() as c:
                    w = dict(c.execute("SELECT * FROM watch WHERE id=?", (wid,)).fetchone())
                return {"ok": True, "watch": w, "read": bool(p)}
            with db.conn() as c:
                ws = db.rows(c, "SELECT * FROM watch ORDER BY added DESC")
                names = {r["id"]: r["name"] for r in c.execute("SELECT id, name FROM site")}
            for w in ws:
                w["site_name"] = names.get(w["site"], w["site"])
            return {"watch": ws}
        mm = m(r"/api/watch/(\d+)(?:/(delete|check))?")
        if mm:
            wid = int(mm.group(1))
            with db.conn() as c:
                w = c.execute("SELECT * FROM watch WHERE id=?", (wid,)).fetchone()
            if not w:
                return {"error": "Not found."}, 404
            w = dict(w)
            if P and mm.group(2) == "delete":
                with db._lock, db.conn() as c:
                    c.execute("DELETE FROM watch WHERE id=?", (wid,))
                    c.execute("DELETE FROM price WHERE key=?", (f"w:{wid}",))
                return {"ok": True}
            if P and mm.group(2) == "check":
                p = hunter.check_watch(w)
                return {"ok": bool(p), "error": "" if p else "Couldn't read the price just now."}
            if P:
                with db._lock, db.conn() as c:
                    c.execute("UPDATE watch SET target=?, notified_price=NULL WHERE id=?", (_num(b.get("target")), wid))
                return {"ok": True}
            w["history"] = history(f"w:{wid}")
            return w

        # alerts
        if path == "/api/alerts":
            if P:
                words = re.sub(r"\s+", " ", str(b.get("words") or "")).strip()
                if len(words) < 2:
                    return {"error": "Type the words to look for."}, 400
                with db._lock, db.conn() as c:
                    c.execute("INSERT INTO alert (words, max_price, min_pct, added) VALUES (?,?,?,?)",
                              (words, _num(b.get("max_price")), int(_num(b.get("min_pct"), 0)) or None, time.time()))
                return {"ok": True}
            with db.conn() as c:
                al = db.rows(c, "SELECT * FROM alert ORDER BY added DESC")
                s = db.settings()
                for a in al:
                    qq = ["hidden=0", "pct>=?"]
                    args = [a["min_pct"] or s["min_pct"]]
                    for w in a["words"].lower().split():
                        qq.append("LOWER(title) LIKE ?")
                        args.append(f"%{w}%")
                    if a["max_price"]:
                        qq.append("price<=?")
                        args.append(a["max_price"])
                    a["matches"] = c.execute(f"SELECT COUNT(*) FROM deal WHERE {' AND '.join(qq)}", args).fetchone()[0]
            return {"alerts": al}
        mm = m(r"/api/alerts/(\d+)/(delete|toggle)")
        if mm and P:
            with db._lock, db.conn() as c:
                if mm.group(2) == "delete":
                    c.execute("DELETE FROM alert WHERE id=?", (int(mm.group(1)),))
                else:
                    c.execute("UPDATE alert SET enabled=1-enabled WHERE id=?", (int(mm.group(1)),))
            return {"ok": True}

        # what to hunt
        if path == "/api/hunts":
            if P:
                qq = re.sub(r"\s+", " ", str(b.get("query") or "")).strip()
                if len(qq) < 2:
                    return {"error": "Type what to hunt for."}, 400
                kinds = ",".join(k for k in str(b.get("kinds") or "").split(",") if k in S.KINDS)
                with db._lock, db.conn() as c:
                    c.execute("INSERT INTO hunt (query, kinds) VALUES (?,?)", (qq, kinds))
                return {"ok": True}
            with db.conn() as c:
                return {"hunts": db.rows(c, "SELECT * FROM hunt ORDER BY query"), "kinds": S.KINDS}
        mm = m(r"/api/hunts/(\d+)/(delete|toggle)")
        if mm and P:
            with db._lock, db.conn() as c:
                if mm.group(2) == "delete":
                    c.execute("DELETE FROM hunt WHERE id=?", (int(mm.group(1)),))
                else:
                    c.execute("UPDATE hunt SET enabled=1-enabled WHERE id=?", (int(mm.group(1)),))
            return {"ok": True}

        # shops
        if path == "/api/sites":
            if P:
                name = str(b.get("name") or "").strip()
                url = str(b.get("search_url") or "").strip()
                if not name or not re.match(r"^https?://", url):
                    return {"error": "Give the shop a name and its search address (starting https://)."}, 400
                if "{q}" not in url:
                    return {"error": "Put {q} in the address where the search words go, e.g. https://shop.in/search?q={q}"}, 400
                sid = "c-" + re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:30]
                with db._lock, db.conn() as c:
                    if c.execute("SELECT 1 FROM site WHERE id=?", (sid,)).fetchone():
                        return {"error": "There's already a shop with that name."}, 400
                    c.execute("INSERT INTO site (id, name, kind, search_url, builtin, enabled) VALUES (?,?,?,?,0,1)", (sid, name, "custom", url))
                return {"ok": True, "id": sid}
            with db.conn() as c:
                ss = db.rows(c, "SELECT * FROM site ORDER BY builtin DESC, name")
                for s in ss:
                    s["deals"] = c.execute("SELECT COUNT(*) FROM deal WHERE site=? AND hidden=0", (s["id"],)).fetchone()[0]
            return {"sites": ss, "kinds": S.KINDS}
        mm = m(r"/api/sites/([a-z0-9-]+)(?:/(delete|test))?")
        if mm and P:
            sid = mm.group(1)
            with db.conn() as c:
                s = c.execute("SELECT * FROM site WHERE id=?", (sid,)).fetchone()
            if not s:
                return {"error": "Not found."}, 404
            s = dict(s)
            if mm.group(2) == "delete":
                if s["builtin"]:
                    return {"error": "Built-in shops can be switched off, not removed."}, 400
                with db._lock, db.conn() as c:
                    c.execute("DELETE FROM site WHERE id=?", (sid,))
                return {"ok": True}
            if mm.group(2) == "test":
                qq = str(b.get("q") or "earbuds").strip()
                t0 = time.time()
                try:
                    found, note, url = hunter.search(s, qq)
                except fetch.FetchError as e:
                    hunter._site_status(sid, False, error=str(e))
                    return {"ok": False, "error": str(e), "items": [], "secs": round(time.time() - t0, 1)}
                if found:
                    hunter._site_status(sid, True, len(found))
                else:
                    hunter._site_status(sid, False, error=note)
                return {"ok": bool(found), "error": note, "url": url, "secs": round(time.time() - t0, 1),
                        "items": found[:25], "deals": sum(1 for p in found if p["pct"] >= db.get("min_pct"))}
            with db._lock, db.conn() as c:
                if "enabled" in b:
                    c.execute("UPDATE site SET enabled=? WHERE id=?", (1 if b["enabled"] else 0, sid))
                if not s["builtin"] and b.get("search_url"):
                    c.execute("UPDATE site SET search_url=? WHERE id=?", (str(b["search_url"]).strip(), sid))
            return {"ok": True}

        # deal feeds
        if path == "/api/feeds":
            if P:
                name, url = str(b.get("name") or "").strip(), str(b.get("url") or "").strip()
                if not name or not re.match(r"^https?://", url):
                    return {"error": "Give the feed a name and its address (starting https://)."}, 400
                with db._lock, db.conn() as c:
                    c.execute("INSERT INTO feed (name, url) VALUES (?,?)", (name, url))
                return {"ok": True}
            with db.conn() as c:
                return {"feeds": db.rows(c, "SELECT * FROM feed ORDER BY name")}
        mm = m(r"/api/feeds/(\d+)(?:/(delete|test|toggle))?")
        if mm and P:
            fid = int(mm.group(1))
            with db.conn() as c:
                f = c.execute("SELECT * FROM feed WHERE id=?", (fid,)).fetchone()
            if not f:
                return {"error": "Not found."}, 404
            with db._lock, db.conn() as c:
                if mm.group(2) == "delete":
                    c.execute("DELETE FROM feed WHERE id=?", (fid,))
                    return {"ok": True}
                if mm.group(2) == "toggle":
                    c.execute("UPDATE feed SET enabled=1-enabled WHERE id=?", (fid,))
                    return {"ok": True}
            try:
                items = hunter.read_feed(dict(f))
            except Exception as e:
                with db._lock, db.conn() as c:
                    c.execute("UPDATE feed SET last_at=?, last_error=? WHERE id=?", (time.time(), str(e)[:300], fid))
                return {"ok": False, "error": str(e), "items": []}
            with db._lock, db.conn() as c:
                c.execute("UPDATE feed SET last_at=?, last_ok=?, last_count=?, last_error='' WHERE id=?", (time.time(), time.time(), len(items), fid))
            return {"ok": True, "items": items[:25], "deals": sum(1 for p in items if p["pct"] >= db.get("min_pct"))}

        # settings and alerts out
        if path == "/api/settings":
            if P:
                keep = {}
                for k in ("min_pct", "wow_pct", "hunt_every", "watch_every", "feed_every", "gap", "keep_days"):
                    if k in b:
                        v = _num(b[k])
                        lo, hi = {"min_pct": (5, 95), "wow_pct": (10, 99), "hunt_every": (30, 1440), "watch_every": (15, 1440),
                                  "feed_every": (5, 240), "gap": (2, 60), "keep_days": (3, 365)}[k]
                        if v is None or not lo <= v <= hi:
                            return {"error": f"{k.replace('_', ' ')} must be between {lo} and {hi}."}, 400
                        keep[k] = v
                for k in ("telegram_token", "telegram_chat", "ntfy_url"):
                    if k in b:
                        keep[k] = str(b[k] or "").strip()
                if b.get("password"):
                    if len(str(b["password"])) < 6:
                        return {"error": "Use at least 6 characters for the password."}, 400
                    salt = secrets.token_hex(8)
                    keep.update(pw=_hash(str(b["password"]), salt), salt=salt, pw_changed=time.time() - 1)
                db.set_settings(keep)
                hunter.wake()
                return {"ok": True}
            s = db.settings()
            return {k: v for k, v in s.items() if k not in ("pw", "salt", "secret", "pw_changed")}
        if path == "/api/notify/test" and P:
            s = db.settings()
            if not ((s["telegram_token"] and s["telegram_chat"]) or s["ntfy_url"]):
                return {"error": "Set up Telegram or ntfy first, and save."}, 400
            errs = notify.send("Sasta is set up: deals will come here.", "")
            return {"ok": not errs, "error": "; ".join(errs)}
        if path == "/api/notices":
            with db.conn() as c:
                return {"notices": db.rows(c, "SELECT * FROM notice ORDER BY id DESC LIMIT 100")}
        return {"error": "Not found."}, 404

    # ---------------------------------------------------------------- the app's files
    def static(self, path):
        if path in ("", "/"):
            path = "/index.html"
        f = os.path.normpath(os.path.join(STATIC, path.lstrip("/")))
        if not f.startswith(STATIC) or not os.path.isfile(f):
            f = os.path.join(STATIC, "index.html")
        with open(f, "rb") as fh:
            data = fh.read()
        ctype = mimetypes.guess_type(f)[0] or "application/octet-stream"
        if f.endswith(".webmanifest"):
            ctype = "application/manifest+json"
        self.send_response(200)
        self.send_header("Content-Type", ctype + ("; charset=utf-8" if ctype.startswith("text/") or "javascript" in ctype else ""))
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


def main():
    db.init()
    hunter.start()
    print(f"Sasta {VERSION} on port {PORT}", flush=True)
    ThreadingHTTPServer(("0.0.0.0", PORT), H).serve_forever()


if __name__ == "__main__":
    main()
