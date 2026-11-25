"""The hunter: runs all the time in the background.
- Every few minutes it reads the deal feeds (deal communities' RSS).
- Every few hours it searches every shop for everything on the hunt list (sorted / filtered by discount where the shop
  allows), and keeps what's at least the minimum % off.
- It checks watched products' prices.
- It keeps each product's price over time, so a deal shows its usual price and whether it's the lowest seen: a big
  "% off" on an inflated MRP doesn't fool it.
- New deals that are very good (the "can't resist" %), or that match an alert, are sent to you."""
import re
import threading
import time
import urllib.parse
from concurrent.futures import ThreadPoolExecutor
from xml.etree import ElementTree as ET

import db
import extract
import fetch
import notify
import sites as S

state = {"hunting": False, "started": 0, "done": 0, "total": 0, "last_hunt": 0, "last_feeds": 0, "now": "", "found": 0}
_wake = threading.Event()
_hunt_lock = threading.Lock()


def _key(site, p):
    u = p.get("url") or ""
    if u:
        sp = urllib.parse.urlsplit(u)
        dp = re.search(r"/dp/([A-Z0-9]{10})", sp.path)
        if dp:
            return f"{site}:dp/{dp.group(1)}"
        pid = urllib.parse.parse_qs(sp.query).get("pid")
        return f"{site}:{sp.netloc.replace('www.', '')}{sp.path.rstrip('/')}" + (f"?pid={pid[0]}" if pid else "")
    return f"{site}:{re.sub(r'[^a-z0-9]+', ' ', p['title'].lower()).strip()}"


def _site_names():
    with db.conn() as c:
        return {r["id"]: r["name"] for r in c.execute("SELECT id, name FROM site")}


# ------------------------------------------------------------------ keeping what's found
def record(items, site, source, query="", min_pct=None, key_prefix=None):
    """Keep the deals among these products, and every known product's new price. Returns the new deals."""
    s = db.settings()
    min_pct = s["min_pct"] if min_pct is None else min_pct
    now, new = time.time(), []
    with db._lock, db.conn() as c:
        for p in items:
            k = _key(key_prefix or site, p)
            old = c.execute("SELECT * FROM deal WHERE key=?", (k,)).fetchone()
            if old is None and (p.get("pct") or 0) < min_pct:
                continue
            last = c.execute("SELECT price FROM price WHERE key=? ORDER BY t DESC LIMIT 1", (k,)).fetchone()
            if not last or abs(last["price"] - p["price"]) >= 0.5:
                c.execute("INSERT INTO price (key, t, price) VALUES (?,?,?)", (k, now, p["price"]))
            hist = [(r["t"], r["price"]) for r in c.execute("SELECT t, price FROM price WHERE key=? AND t>? ORDER BY t", (k, now - 90 * 86400))]
            low = min(x[1] for x in hist) if hist else p["price"]
            usual = usual_price(hist, now)
            if old is None:
                cur = c.execute("""INSERT INTO deal (key, site, title, url, image, price, mrp, pct, source, query, first_seen, last_seen, low, usual)
                    VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?)""", (k, site, p["title"], p["url"], p.get("image") or "", p["price"], p.get("mrp"),
                                                           p.get("pct") or 0, source, query, now, now, low, usual))
                d = dict(c.execute("SELECT * FROM deal WHERE id=?", (cur.lastrowid,)).fetchone())
                new.append(d)
            else:
                c.execute("""UPDATE deal SET title=?, url=COALESCE(NULLIF(?, ''), url), image=COALESCE(NULLIF(?, ''), image), price=?, mrp=?, pct=?,
                    last_seen=?, low=?, usual=? WHERE id=?""", (p["title"], p["url"], p.get("image") or "", p["price"], p.get("mrp"),
                                                                p.get("pct") or 0, now, low, usual, old["id"]))
                if (p.get("pct") or 0) >= min_pct and old["price"] and p["price"] <= old["price"] * 0.9 and p["price"] <= low:
                    d = dict(c.execute("SELECT * FROM deal WHERE id=?", (old["id"],)).fetchone())
                    d["dropped_from"] = old["price"]
                    new.append(d)               # an even lower price than before: worth telling again
    if new:
        _tell(new)
    return new


def usual_price(hist, now, days=7):
    """The price a product has sold at for the longest over the last 60 days, once it's been seen for a week
    (before that, nobody can say what's usual). hist: (time, price) at each change, oldest first."""
    hist = [x for x in hist if x[0] > now - 60 * 86400] or hist[-1:]
    if not hist or now - hist[0][0] < days * 86400:
        return None
    held = {}
    for i, (t, price) in enumerate(hist):
        end = hist[i + 1][0] if i + 1 < len(hist) else now
        held[price] = held.get(price, 0) + (end - t)
    return max(held.items(), key=lambda x: x[1])[0]


def is_real(d):
    """A real deal: clearly below the price it usually sells at. A product always at "75% off" isn't one: that's its
    everyday price against a high MRP. Until a product has been seen for a week, it gets the benefit of the doubt."""
    if not d.get("usual"):
        return True
    return d["price"] <= d["usual"] * 0.95


def _matches(alert, d):
    words = [w for w in re.split(r"\s+", (alert["words"] or "").lower()) if w]
    t = (d["title"] or "").lower()
    if not words or not all(w in t for w in words):
        return False
    if alert["max_price"] and d["price"] > alert["max_price"]:
        return False
    if (d.get("pct") or 0) < (alert["min_pct"] or db.get("min_pct")):
        return False
    return True


def _tell(deals):
    s = db.settings()
    names = _site_names()
    with db.conn() as c:
        alerts = db.rows(c, "SELECT * FROM alert WHERE enabled=1")
    for d in deals:
        d["site_name"] = names.get(d["site"], d["site"])
        why = ""
        hit = next((a for a in alerts if _matches(a, d)), None)
        if hit:
            why = f"Matches your alert: {hit['words']}"
        elif (d.get("pct") or 0) >= s["wow_pct"] and is_real(d):
            why = "Can't-resist deal"
        if d.get("dropped_from"):
            why = (why + " · " if why else "") + f"price fell from ₹{d['dropped_from']:,.0f}"
            if not hit and (d.get("pct") or 0) < s["wow_pct"]:
                continue
        if not why:
            continue
        notify.send(notify.deal_text(d, why), d.get("url") or "", d.get("image") or "", d["id"])
        with db._lock, db.conn() as c:
            c.execute("UPDATE deal SET notified=1 WHERE id=?", (d["id"],))


# ------------------------------------------------------------------ shops
def search(site, q, plain=False):
    """Products a shop shows for these words (plain: its normal search, not sorted by discount)."""
    url = S.search_url(S.plain(site["search_url"]) if plain else site["search_url"], q)
    page = fetch.get(url)
    found = extract.products(page, url)
    note = ""
    if not found:
        low = page.lower()
        if "captcha" in low or "robot check" in low or "are you a human" in low:
            note = "The shop showed a robot check instead of results."
        elif len(page) < 3000:
            note = "The shop sent back an almost empty page."
        else:
            note = "The page came, but no products with prices could be read from it."
    return found, note, url


def _site_status(sid, ok, count=0, error=""):
    with db._lock, db.conn() as c:
        if ok:
            c.execute("UPDATE site SET last_at=?, last_ok=?, last_count=?, last_error='' WHERE id=?", (time.time(), time.time(), count, sid))
        else:
            c.execute("UPDATE site SET last_at=?, last_error=? WHERE id=?", (time.time(), error[:300], sid))


def _hunt_site(site, queries):
    """One shop, every hunt word. A search with no results is normal; three refusals in a row (blocked, robot check,
    unreachable) mean the shop isn't answering, so it's left till the next hunt."""
    fails, total, last_note = 0, 0, ""
    for q in queries:
        state["now"] = f"{site['name']}: {q}"
        try:
            found, note, _ = search(site, q)
            total += len(found)
            record(found, site["id"], "hunt", q)
            if found:
                fails = 0
            elif note:
                last_note = note
                if "robot" in note:
                    raise fetch.FetchError(note)
        except fetch.FetchError as e:
            fails += 1
            last_note = str(e)
            if fails >= 3:
                state["done"] += len(queries) - queries.index(q) - 1
                break
        except Exception as e:                   # a page the reader couldn't handle: next one
            last_note = f"reading failed: {e}"
        finally:
            state["done"] += 1
    if total:
        _site_status(site["id"], True, total)
    else:
        _site_status(site["id"], False, error=last_note or "No products read in the whole hunt.")


def hunt():
    """Search every enabled shop for everything on the hunt list, the shops in parallel."""
    if not _hunt_lock.acquire(blocking=False):
        return
    try:
        fetch.GAP = float(db.get("gap") or 6)
        with db.conn() as c:
            shops = db.rows(c, "SELECT * FROM site WHERE enabled=1")
            hunts = db.rows(c, "SELECT * FROM hunt WHERE enabled=1")
        plan = []
        for s in shops:
            qs = [h["query"] for h in hunts if not h["kinds"] or s["kind"] in h["kinds"].split(",") or s["kind"] == "custom"]
            if qs:
                plan.append((s, qs))
        state.update(hunting=True, started=time.time(), done=0, total=sum(len(q) for _, q in plan), now="")
        with ThreadPoolExecutor(max_workers=max(1, len(plan))) as ex:
            for s, qs in plan:
                ex.submit(_hunt_site, s, qs)
        state["last_hunt"] = time.time()
        _prune()
    finally:
        state.update(hunting=False, now="")
        _hunt_lock.release()


def compare(q):
    """One product across every enabled shop, live: the shops' normal search, closest matches, cheapest first."""
    with db.conn() as c:
        shops = db.rows(c, "SELECT * FROM site WHERE enabled=1")
    words = [w for w in re.split(r"[^a-z0-9]+", q.lower()) if len(w) > 1]
    out, status = [], {}

    def one(s):
        try:
            found, note, url = search(s, q, plain=True)
            status[s["id"]] = {"name": s["name"], "count": len(found), "error": note if not found else "", "url": url}
            return s, found
        except fetch.FetchError as e:
            status[s["id"]] = {"name": s["name"], "count": 0, "error": str(e), "url": ""}
            return s, []

    with ThreadPoolExecutor(max_workers=max(1, len(shops))) as ex:
        for s, found in ex.map(one, shops):
            for p in found[:30]:
                t = p["title"].lower()
                hit = sum(1 for w in words if w in t)
                if words and hit < max(1, (len(words) + 1) // 2):
                    continue
                out.append({**p, "site": s["id"], "site_name": s["name"], "match": hit})
            record(found, s["id"], "compare", q)
    out.sort(key=lambda p: (-p["match"], p["price"]))
    best = {}
    for p in out:
        if p["site"] not in best or p["price"] < best[p["site"]]["price"] and p["match"] >= best[p["site"]]["match"]:
            best[p["site"]] = p
    return {"q": q, "items": sorted(out, key=lambda p: p["price"]), "best": sorted(best.values(), key=lambda p: p["price"]), "shops": status}


# ------------------------------------------------------------------ deal feeds
def _tag(el):
    return el.tag.split("}")[-1].lower() if isinstance(el.tag, str) else ""


def parse_feed(text):
    """Items of an RSS or Atom feed: title, link, image, text."""
    try:
        root = ET.fromstring(text.encode("utf-8") if isinstance(text, str) else text)
    except ET.ParseError:
        raise fetch.FetchError("this isn't an RSS or Atom feed")
    items = []
    for it in root.iter():
        if _tag(it) not in ("item", "entry"):
            continue
        d = {"title": "", "link": "", "image": "", "text": ""}
        for ch in it:
            t = _tag(ch)
            if t == "title":
                d["title"] = (ch.text or "").strip()
            elif t == "link":
                d["link"] = (ch.get("href") or ch.text or "").strip() if not d["link"] or ch.get("rel") in (None, "alternate") else d["link"]
            elif t in ("description", "summary", "content", "encoded"):
                d["text"] = ch.text or d["text"]
            elif t in ("enclosure", "content", "thumbnail") and ch.get("url"):
                d["image"] = d["image"] or ch.get("url")
        if not d["image"]:
            m = re.search(r'<img[^>]+src=["\']([^"\']+)', d["text"] or "")
            d["image"] = m.group(1) if m else ""
        if d["title"]:
            items.append(d)
    return items


def read_feed(f):
    page = fetch.get(f["url"], accept="application/rss+xml,application/atom+xml,application/xml,text/xml;q=0.9,*/*;q=0.5", gap=2)
    out = []
    for it in parse_feed(page):
        price, mrp, pct = extract.from_text(it["title"] + " " + extract._clean(it["text"])[:400])
        if not price:
            continue
        out.append({"title": extract._clean(it["title"]), "price": price, "mrp": mrp, "pct": pct or 0, "url": it["link"], "image": it["image"]})
    return out


def feeds():
    with db.conn() as c:
        fl = db.rows(c, "SELECT * FROM feed WHERE enabled=1")
        shops = db.rows(c, "SELECT * FROM site")
    for f in fl:
        try:
            items = read_feed(f)
            for p in items:                         # a deal post that links straight to a shop counts as that shop's
                sid = S.site_for_url(p["url"], shops)
                record([p], sid if sid in {s["id"] for s in shops} else f"feed:{f['id']}", "feed", key_prefix=f"feed{f['id']}")
            with db._lock, db.conn() as c:
                c.execute("UPDATE feed SET last_at=?, last_ok=?, last_count=?, last_error='' WHERE id=?", (time.time(), time.time(), len(items), f["id"]))
        except Exception as e:
            with db._lock, db.conn() as c:
                c.execute("UPDATE feed SET last_at=?, last_error=? WHERE id=?", (time.time(), str(e)[:300], f["id"]))
    state["last_feeds"] = time.time()


# ------------------------------------------------------------------ watched products
def check_watch(w):
    try:
        page = fetch.get(w["url"])
        p = extract.product(page, w["url"])
        if not p:
            raise fetch.FetchError("couldn't read a price on the page")
    except Exception as e:
        with db._lock, db.conn() as c:
            c.execute("UPDATE watch SET last_at=?, last_error=? WHERE id=?", (time.time(), str(e)[:300], w["id"]))
        return None
    now, k = time.time(), f"w:{w['id']}"
    with db._lock, db.conn() as c:
        last = c.execute("SELECT price FROM price WHERE key=? ORDER BY t DESC LIMIT 1", (k,)).fetchone()
        if not last or abs(last["price"] - p["price"]) >= 0.5:
            c.execute("INSERT INTO price (key, t, price) VALUES (?,?,?)", (k, now, p["price"]))
        low = min(p["price"], w["low"] or p["price"])
        high = max(p["price"], w["high"] or p["price"])
        c.execute("""UPDATE watch SET title=CASE WHEN title='' OR title IS NULL THEN ? ELSE title END, image=COALESCE(NULLIF(image,''), ?),
            price=?, mrp=?, low=?, high=?, last_at=?, last_error='' WHERE id=?""", (p["title"], p.get("image") or "", p["price"], p.get("mrp"), low, high, now, w["id"]))
    why = ""
    if w["target"] and p["price"] <= w["target"] and w.get("notified_price") != p["price"]:
        why = f"At or below your target ₹{w['target']:,.0f}"
    elif w["price"] and p["price"] <= w["price"] * 0.9 and p["price"] <= (w["low"] or p["price"]):
        why = f"Price fell from ₹{w['price']:,.0f}, the lowest seen"
    if why:
        d = {**p, "title": w["title"] or p["title"], "site": w["site"], "site_name": _site_names().get(w["site"], w["site"]), "low": low}
        notify.send(notify.deal_text(d, why), w["url"], p.get("image") or w.get("image") or "")
        with db._lock, db.conn() as c:
            c.execute("UPDATE watch SET notified_price=? WHERE id=?", (p["price"], w["id"]))
    return p


def _prune():
    keep = float(db.get("keep_days") or 30) * 86400
    with db._lock, db.conn() as c:
        c.execute("DELETE FROM deal WHERE last_seen<? AND saved=0", (time.time() - keep,))
        c.execute("DELETE FROM price WHERE key NOT LIKE 'w:%' AND key NOT IN (SELECT key FROM deal)")


# ------------------------------------------------------------------ the loop
def wake():
    _wake.set()


def run_hunt_now():
    threading.Thread(target=hunt, daemon=True).start()


def loop():
    time.sleep(5)
    while True:
        try:
            s = db.settings()
            now = time.time()
            if now - state["last_feeds"] >= float(s["feed_every"]) * 60:
                feeds()
            if not state["hunting"] and now - state["last_hunt"] >= float(s["hunt_every"]) * 60:
                run_hunt_now()
            with db.conn() as c:
                due = db.rows(c, "SELECT * FROM watch WHERE last_at IS NULL OR last_at<? ORDER BY last_at LIMIT 5",
                              (now - float(s["watch_every"]) * 60,))
            for w in due:
                check_watch(w)
        except Exception as e:                       # never stop hunting
            print("hunter:", e, flush=True)
        _wake.wait(30)
        _wake.clear()


def start():
    with db.conn() as c:                             # carry on the timings after a restart
        r = c.execute("SELECT MAX(last_at) FROM site").fetchone()[0]
        f = c.execute("SELECT MAX(last_at) FROM feed").fetchone()[0]
    state["last_hunt"] = r or 0
    state["last_feeds"] = f or 0
    threading.Thread(target=loop, daemon=True).start()
