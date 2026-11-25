"""A pretend shop for testing Sasta end to end, with pages shaped like real shops' (made-up products):
/search?q=...  search results in __NEXT_DATA__ (like Meesho, JioMart, BigBasket)
/az?k=...      search results as Amazon-style cards
/p/<n>         a product page with schema.org JSON-LD
/feed.xml      a deal community's RSS feed
/ntfy          records notifications sent to it (GET /ntfy/log lists them)
/price/<n>/<p> sets product n's price (to test watching)"""
import json
import sys
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlsplit

IMG = "data:image/svg+xml;utf8," + "<svg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 100 100'><rect width='100' height='100' fill='%23{c}'/><text x='50' y='62' font-size='34' text-anchor='middle' fill='white' font-family='Arial'>{t}</text></svg>"

PRODUCTS = [
    ("boAt Airdopes 141 Bluetooth Earbuds, 42H playtime", "earbuds", 899, 4490, "e8452c", "🎧"),
    ("Noise Buds VS104 Truly Wireless Earbuds", "earbuds", 1099, 3999, "3d6ae0", "🎧"),
    ("JBL Tune 230NC TWS Earbuds", "earbuds", 4999, 7999, "222222", "🎧"),
    ("Realme Buds T110 Earbuds", "earbuds", 1299, 1999, "f2b705", "🎧"),
    ("Philips Air Fryer HD9200 4.1 L", "air fryer", 4999, 9995, "2e7d32", "🍟"),
    ("Pigeon Healthifry Air Fryer 4.2 L", "air fryer", 2299, 6995, "6a1b9a", "🍟"),
    ("Inalsa Air Fryer Nutri Fry", "air fryer", 3999, 5995, "00838f", "🍟"),
    ("Fire-Boltt Ninja Call Pro Smartwatch", "smartwatch", 1199, 9999, "37474f", "⌚"),
    ("Noise ColorFit Pulse 4 Smartwatch", "smartwatch", 1999, 6999, "ad1457", "⌚"),
    ("Amazfit Bip 5 Smart Watch", "smartwatch", 6999, 8999, "455a64", "⌚"),
    ("Puma Men's Running Shoes Softride", "sports shoes", 1799, 5999, "d84315", "👟"),
    ("Campus North Plus Running Shoes", "sports shoes", 899, 1799, "5d4037", "👟"),
    ("Happilo Premium California Almonds 500 g", "dry fruits", 449, 899, "8d6e63", "🌰"),
]
HISTORY_PRICE = {}            # product n -> price now (to test watching)
NOTES = []


def price(n):
    return HISTORY_PRICE.get(n, PRODUCTS[n][2])


def item(n, base):
    t, q, p, mrp, c, e = PRODUCTS[n]
    return {"name": t, "sp": price(n), "mrp": mrp, "url": f"{base}/p/{n}", "images": [IMG.format(c=c, t=e)]}


class H(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def send(self, body, ctype="text/html; charset=utf-8", code=200):
        b = body.encode()
        self.send_response(code)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(b)))
        self.end_headers()
        self.wfile.write(b)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n).decode("utf-8", "replace")
        if self.path.startswith("/ntfy"):
            NOTES.append({"text": body, "click": self.headers.get("Click", ""), "title": self.headers.get("Title", "")})
            return self.send("{}", "application/json")
        self.send("no", code=404)

    def do_GET(self):
        u = urlsplit(self.path)
        q = {k: v[-1] for k, v in parse_qs(u.query).items()}
        base = f"http://{self.headers.get('Host')}"
        words = (q.get("q") or q.get("k") or "").lower()
        hits = [n for n, p in enumerate(PRODUCTS) if words and all(w in p[0].lower() or w in p[1] for w in words.split())]
        if u.path == "/search":
            data = {"props": {"pageProps": {"results": {"products": [item(n, base) for n in hits], "total": len(hits)}}}}
            return self.send(f'<html><body><div id="__next"></div><script id="__NEXT_DATA__" type="application/json">{json.dumps(data)}</script>'
                             + "<!-- " + "x" * 4000 + " --></body></html>")
        if u.path == "/az":
            cards = "".join(f'''<div data-component-type="s-search-result" data-asin="B0FAKE{n:04d}"><h2><a href="/dp/B0FAKE{n:04d}"><span>{PRODUCTS[n][0]}</span></a></h2>
                <img class="s-image" src="{IMG.format(c=PRODUCTS[n][4], t=PRODUCTS[n][5])}"><span class="a-price"><span class="a-offscreen">₹{price(n):,}</span></span>
                <span class="a-price a-text-price"><span class="a-offscreen">₹{PRODUCTS[n][3]:,}</span></span></div>''' for n in hits)
            return self.send(f"<html><body>{cards}<!-- {'x' * 4000} --></body></html>")
        if u.path.startswith("/p/"):
            n = int(u.path.split("/")[2])
            t, _, _, mrp, c, e = PRODUCTS[n]
            ld = {"@context": "https://schema.org", "@type": "Product", "name": t, "image": IMG.format(c=c, t=e),
                  "offers": {"@type": "Offer", "price": price(n), "priceCurrency": "INR",
                             "priceSpecification": {"@type": "UnitPriceSpecification", "priceType": "https://schema.org/ListPrice", "price": mrp}}}
            return self.send(f'<html><head><title>{t}</title><script type="application/ld+json">{json.dumps(ld)}</script></head><body>{t}</body></html>')
        if u.path.startswith("/price/"):
            _, _, n, p = u.path.split("/")
            HISTORY_PRICE[int(n)] = float(p)
            return self.send("ok")
        if u.path == "/feed.xml":
            items = [("Loot: Ambrane 20000mAh Power Bank at Rs 799 (MRP Rs 2,999)", f"{base}/p/0"),
                     ("Wildcraft backpack ₹649, worth ₹2,199 (70% off)", f"{base}/deal/2"),
                     ("Maggi 12-pack at Rs 156 (MRP Rs 168)", f"{base}/deal/3"),
                     ("Bank offer: 10% instant discount with HDFC cards", f"{base}/deal/4")]
            xml = "".join(f"<item><title>{t}</title><link>{l}</link><description>Grab it fast</description></item>" for t, l in items)
            return self.send(f'<?xml version="1.0"?><rss version="2.0"><channel><title>Fake deals</title>{xml}</channel></rss>', "application/rss+xml")
        if u.path == "/ntfy/log":
            return self.send(json.dumps(NOTES), "application/json")
        self.send("not found", code=404)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1]) if len(sys.argv) > 1 else 8791), H).serve_forever()
