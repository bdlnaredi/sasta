"""Reading products and prices out of a shop's page, whatever the shop.

Three ways, tried together and merged:
1. Product data shops publish for search engines (JSON-LD: schema.org Product, Offer, ItemList).
2. The data a shop embeds in the page for its own app (__NEXT_DATA__, window.__INITIAL_STATE__ and the like): every
   object in it that has a name and a price is taken as a product, with its MRP if it has one.
3. Amazon's search result cards, and price tags in a product page (Amazon, Open Graph meta tags).
Each product: title, price, mrp (when known), pct (discount off MRP), url, image."""
import html as htmllib
import json
import re
import urllib.parse

TITLE_KEYS = ("name", "title", "productName", "product_name", "displayName", "display_name", "productTitle", "brandName_productName")
PRICE_KEYS = ("finalPrice", "sellingPrice", "selling_price", "offerPrice", "offer_price", "discountedPrice", "discounted_price",
              "salePrice", "sale_price", "specialPrice", "special_price", "price", "sp", "currentPrice", "current_price",
              "effectivePrice", "fsp", "dealPrice", "lowPrice", "value")
MRP_KEYS = ("mrp", "MRP", "maximumRetailPrice", "maxRetailPrice", "listPrice", "list_price", "strikeOffPrice", "strikeOff",
            "strikePrice", "originalPrice", "original_price", "wasPrice", "regularPrice", "basePrice", "price_mrp", "highPrice")
URL_KEYS = ("url", "productUrl", "product_url", "landingUrl", "landingPageUrl", "smartUrl", "pdpUrl", "pdp_url", "href", "link", "slug", "seo_url", "seoUrl")
IMG_KEYS = ("image", "imageUrl", "image_url", "images", "imageUrls", "searchImage", "thumbnail", "thumbnailUrl", "img", "defaultImage", "primaryImage")


def _num(v):
    if isinstance(v, bool) or v is None:
        return None
    if isinstance(v, (int, float)):
        return float(v)
    if isinstance(v, dict):
        for k in ("value", "amount", "decimalValue", "formattedValue", "displayValue", "price"):
            if k in v:
                return _num(v[k])
        return None
    if isinstance(v, str):
        s = v.replace(",", "").replace("₹", "").replace("Rs.", "").replace("Rs", "").replace("INR", "").strip()
        m = re.match(r"^-?\d+(\.\d+)?$", s)
        return float(s) if m else None
    return None


def _clean(t):
    t = htmllib.unescape(re.sub(r"<[^>]+>", " ", str(t or "")))
    return re.sub(r"\s+", " ", t).strip()


def _abs(url, base):
    if not url or not isinstance(url, str):
        return ""
    url = url.strip()
    if url.startswith("//"):
        return "https:" + url
    if url.startswith("http"):
        return url
    return urllib.parse.urljoin(base, url)


def _first_img(v):
    if isinstance(v, str):
        return v
    if isinstance(v, list) and v:
        return _first_img(v[0])
    if isinstance(v, dict):
        for k in ("url", "src", "imageUrl", "secureSrc", "path", "contentUrl"):
            if isinstance(v.get(k), str):
                return v[k]
    return ""


def pct_off(price, mrp):
    if price and mrp and mrp > price > 0:
        return int(round((mrp - price) / mrp * 100))
    return 0


def _product(title, price, mrp, url, image, base):
    title = _clean(title)
    if not title or len(title) < 3 or not price or price <= 0 or price > 5e7:
        return None
    if mrp is not None and (mrp < price or mrp > price * 20):
        mrp = None                                    # not an MRP after all
    return {"title": title[:300], "price": round(price, 2), "mrp": round(mrp, 2) if mrp else None,
            "pct": pct_off(price, mrp), "url": _abs(url, base), "image": _abs(_first_img(image), base)}


# ------------------------------------------------------------------ 1. JSON-LD
def _ld_blocks(page):
    for m in re.finditer(r'<script[^>]+type=["\']application/ld\+json["\'][^>]*>(.*?)</script>', page, re.S | re.I):
        txt = m.group(1).strip()
        try:
            yield json.loads(txt)
        except ValueError:
            try:
                yield json.loads(re.sub(r"[\x00-\x1f]", " ", txt))
            except ValueError:
                continue


def _ld_offer(offers):
    if isinstance(offers, list):
        best = None
        for o in offers:
            p, m = _ld_offer(o)
            if p and (best is None or p < best[0]):
                best = (p, m)
        return best or (None, None)
    if not isinstance(offers, dict):
        return None, None
    price = _num(offers.get("price")) or _num(offers.get("lowPrice"))
    mrp = None
    spec = offers.get("priceSpecification")
    for s in (spec if isinstance(spec, list) else [spec] if spec else []):
        if isinstance(s, dict):
            kind = str(s.get("priceType") or s.get("@type") or "")
            v = _num(s.get("price"))
            if "List" in kind or "Strikethrough" in kind or "MSRP" in kind:
                mrp = v
            elif price is None:
                price = v
    if offers.get("highPrice") and _num(offers.get("highPrice")) != price and mrp is None and offers.get("@type") != "AggregateOffer":
        mrp = _num(offers.get("highPrice"))
    return price, mrp


def _from_ld(page, base):
    out = []

    def walk(o):
        if isinstance(o, list):
            for x in o:
                walk(x)
            return
        if not isinstance(o, dict):
            return
        t = o.get("@type")
        types = t if isinstance(t, list) else [t]
        if "Product" in types or "IndividualProduct" in types:
            price, mrp = _ld_offer(o.get("offers"))
            offers = o.get("offers") if isinstance(o.get("offers"), dict) else {}
            p = _product(o.get("name"), price, mrp, o.get("url") or offers.get("url") or "", o.get("image"), base)
            if p:
                out.append(p)
        for k in ("@graph", "itemListElement", "item", "mainEntity", "hasVariant"):
            if k in o:
                walk(o[k])

    for b in _ld_blocks(page):
        walk(b)
    return out


# ------------------------------------------------------------------ 2. data embedded for the shop's own app
_STATE_MARKERS = (r"window\.__INITIAL_STATE__\s*=", r"window\.__PRELOADED_STATE__\s*=", r"window\.__myx\s*=",
                  r"window\.__APOLLO_STATE__\s*=", r"window\.__NUXT__\s*=", r"window\.__STATE__\s*=",
                  r"window\.__INITIAL_DATA__\s*=", r"window\.initialData\s*=", r"window\.__DATA__\s*=")


def _json_at(page, i):
    """The JSON object or array that starts at or after position i (by matching brackets)."""
    while i < len(page) and page[i] not in "{[":
        if page[i] not in " \t\r\n":
            return None
        i += 1
    if i >= len(page):
        return None
    open_, close = page[i], "}" if page[i] == "{" else "]"
    depth, j, ins, esc = 0, i, False, False
    n = len(page)
    while j < n:
        c = page[j]
        if ins:
            if esc:
                esc = False
            elif c == "\\":
                esc = True
            elif c == '"':
                ins = False
        else:
            if c == '"':
                ins = True
            elif c in "{[":
                depth += 1
            elif c in "}]":
                depth -= 1
                if depth == 0:
                    try:
                        return json.loads(page[i:j + 1])
                    except ValueError:
                        return None
        j += 1
    return None


def _embedded(page):
    for m in re.finditer(r'<script[^>]+id=["\']__NEXT_DATA__["\'][^>]*>(.*?)</script>', page, re.S):
        try:
            yield json.loads(m.group(1))
        except ValueError:
            pass
    for mk in _STATE_MARKERS:
        for m in re.finditer(mk, page):
            d = _json_at(page, m.end())
            if d is not None:
                yield d
    for m in re.finditer(r'<script[^>]+type=["\']application/json["\'][^>]*>(.*?)</script>', page, re.S):
        txt = m.group(1).strip()
        if len(txt) > 200 and ("price" in txt.lower() or "mrp" in txt.lower()):
            try:
                yield json.loads(txt)
            except ValueError:
                pass


def _pick(d, keys):
    for k in keys:
        if k in d and d[k] not in (None, "", [], {}):
            return d[k]
    return None


CONTAINERS = {"price", "prices", "pricing", "priceinfo", "price_info", "pricedetails", "price_details", "offer", "offers",
              "pricinginfo", "pricedata", "pricingdata", "sellingpricedetails", "productprice", "finalprice", "sellingprice", "mrp"}
PCT_KEYS = ("discountPercentage", "discountPercent", "discount_percent", "discount_percentage", "discPercent", "percentageDiscount",
            "discountPercentOff", "percentOff", "savingPercent")


def _prices_in(d, depth=0):
    """Selling price and MRP found in this object or its small price sub-objects (pricing: {finalPrice: {value}})."""
    sells, mrps, pct = [], [], None
    for k, v in d.items():
        if k in MRP_KEYS:
            n = _num(v)
            if n and n > 0:
                mrps.append(n)
                continue
        if k in PRICE_KEYS and not (k == "value" and depth == 0):
            n = _num(v)
            if n and n > 0:
                sells.append(n)
                continue
        if k in PCT_KEYS:
            n = _num(str(v).rstrip("%")) if not isinstance(v, (int, float)) else float(v)
            if n and 1 <= n <= 95:
                pct = n
            continue
        if depth < 2 and k.lower() in CONTAINERS:
            sub = v[0] if isinstance(v, list) and v and isinstance(v[0], dict) else v
            if isinstance(sub, dict):
                p2, m2 = _prices_in(sub, depth + 1)
                if p2:
                    (mrps if k.lower() == "mrp" else sells).append(p2)
                if m2:
                    mrps.append(m2)
    price = min(sells) if sells else None
    mrp = max(mrps) if mrps else None
    if price and not mrp and pct:
        mrp = round(price / (1 - pct / 100.0))
    return price, mrp


def _from_embedded(page, base):
    out, seen = [], set()

    def walk(o, depth):
        if depth > 40:
            return
        if isinstance(o, list):
            for x in o[:500]:
                walk(x, depth + 1)
            return
        if not isinstance(o, dict):
            return
        title = _pick(o, TITLE_KEYS)
        if not isinstance(title, str) and isinstance(o.get("titles"), dict):
            title = _pick(o["titles"], ("title", "newTitle", "subtitle"))
        if isinstance(title, str) and 3 <= len(title) <= 300:
            price, mrp = _prices_in(o)
            if price:
                url = _pick(o, URL_KEYS)
                if isinstance(url, dict):
                    url = _pick(url, ("url", "href", "path"))
                p = _product(title, price, mrp, url if isinstance(url, str) else "", _pick(o, IMG_KEYS), base)
                if p:
                    key = (p["title"].lower(), p["price"])
                    if key not in seen:
                        seen.add(key)
                        out.append(p)
                    return                         # its inside is this product's own detail
        for v in o.values():
            if isinstance(v, (dict, list)):
                walk(v, depth + 1)

    for d in _embedded(page):
        walk(d, 0)
    return out


# ------------------------------------------------------------------ 3. Amazon, and price tags on a product page
def _money(s):
    m = re.search(r"₹\s*([\d,]+(?:\.\d+)?)", s or "")
    return _num(m.group(1)) if m else None


def _from_amazon(page, base):
    out = []
    parts = re.split(r'data-component-type="s-search-result"', page)
    for chunk in parts[1:]:
        chunk = chunk[:30000]
        t = re.search(r"<h2[^>]*>(.*?)</h2>", chunk, re.S)
        title = _clean(t.group(1)) if t else ""
        if not title:
            t = re.search(r'<span class="a-size-[^"]*a-text-normal"[^>]*>(.*?)</span>', chunk, re.S)
            title = _clean(t.group(1)) if t else ""
        pm = re.search(r'<span class="a-price"[^>]*>\s*<span class="a-offscreen">([^<]+)</span>', chunk)
        mm = re.search(r'<span class="a-price a-text-price"[^>]*>\s*<span class="a-offscreen">([^<]+)</span>', chunk)
        u = re.search(r'href="((?:https://www\.amazon\.in)?/(?:[^"]*?/)?dp/[A-Z0-9]{10}[^"]*)"', chunk) or re.search(r'href="(/[^"]*?/sspa/click[^"]*)"', chunk)
        img = re.search(r'class="s-image"[^>]*src="([^"]+)"', chunk) or re.search(r'<img[^>]+src="([^"]+)"[^>]*class="s-image"', chunk)
        url = htmllib.unescape(u.group(1)) if u else ""
        dp = re.search(r"/dp/([A-Z0-9]{10})", url)
        if dp:
            url = f"/dp/{dp.group(1)}"
        p = _product(title, _money(pm.group(1)) if pm else None, _money(mm.group(1)) if mm else None, url, img.group(1) if img else "", base)
        if p:
            out.append(p)
    return out


def _meta(page, prop):
    m = re.search(r'<meta[^>]+(?:property|name|itemprop)=["\']%s["\'][^>]+content=["\']([^"\']*)["\']' % re.escape(prop), page, re.I) or \
        re.search(r'<meta[^>]+content=["\']([^"\']*)["\'][^>]+(?:property|name|itemprop)=["\']%s["\']' % re.escape(prop), page, re.I)
    return htmllib.unescape(m.group(1)).strip() if m else ""


def _from_product_page(page, base):
    """The one product a product page is about: Amazon's price boxes, or Open Graph / itemprop price tags."""
    title = ""
    t = re.search(r'id="productTitle"[^>]*>(.*?)</span>', page, re.S)
    if t:
        title = _clean(t.group(1))
    price = mrp = None
    if title:                                          # Amazon
        box = re.search(r'id="(?:corePriceDisplay_desktop_feature_div|corePrice_feature_div|apex_desktop)"(.*?)</div>\s*</div>\s*</div>', page, re.S)
        zone = box.group(1) if box else page[:600000]
        pm = re.search(r'class="a-price[^"]*priceToPay[^"]*"[^>]*>\s*<span class="a-offscreen">([^<]+)</span>', zone) or \
            re.search(r'<span class="a-price[^"]*"[^>]*data-a-color="price"[^>]*>\s*<span class="a-offscreen">([^<]+)</span>', zone) or \
            re.search(r'<span class="a-offscreen">(₹[^<]+)</span>', zone)
        mm = re.search(r'M\.R\.P\.?:?.*?<span class="a-offscreen">([^<]+)</span>', zone, re.S) or \
            re.search(r'class="a-price a-text-price"[^>]*data-a-strike="true"[^>]*>\s*<span class="a-offscreen">([^<]+)</span>', zone)
        price = _money(pm.group(1)) if pm else None
        mrp = _money(mm.group(1)) if mm else None
    if not price:
        price = _num(_meta(page, "product:price:amount") or _meta(page, "og:price:amount") or _meta(page, "price"))
        mrp = mrp or _num(_meta(page, "product:original_price:amount"))
    if not title:
        title = _meta(page, "og:title") or _clean((re.search(r"<title>(.*?)</title>", page, re.S) or [None, ""])[1])
    img = _meta(page, "og:image")
    if not img:
        m = re.search(r'id="landingImage"[^>]+src="([^"]+)"', page)
        img = m.group(1) if m else ""
    p = _product(title, price, mrp, _meta(page, "og:url") or base, img, base)
    return [p] if p else []


# ------------------------------------------------------------------ together
def products(page, base):
    """Every product found in a search or listing page, best details first, no repeats."""
    found = _from_amazon(page, base) + _from_ld(page, base) + _from_embedded(page, base)
    return _merge(found)


def product(page, base):
    """The product a product page is about (its price now), or None."""
    cands = _from_ld(page, base) + _from_product_page(page, base)
    if not cands:
        cands = _from_embedded(page, base)[:1]
    if not cands:
        return None
    best = cands[0]
    for c in cands[1:]:                              # fill in what the first lacks
        if not best.get("mrp") and c.get("mrp") and abs(c["price"] - best["price"]) < 1:
            best["mrp"] = c["mrp"]
            best["pct"] = pct_off(best["price"], best["mrp"])
        if not best.get("image") and c.get("image"):
            best["image"] = c["image"]
    return best


def _merge(items):
    out, by = [], {}
    for p in items:
        k = (p["url"] or p["title"].lower())
        if k in by:
            q = by[k]
            if not q.get("mrp") and p.get("mrp"):
                q["mrp"], q["pct"] = p["mrp"], pct_off(q["price"], p["mrp"])
            if not q.get("image") and p.get("image"):
                q["image"] = p["image"]
            continue
        by[k] = p
        out.append(p)
    return out


def from_text(text):
    """Price, MRP and % off written in a deal post's title ('Boat Airdopes at Rs 899 (MRP 4,490) 80% off')."""
    t = text or ""
    pct = None
    m = re.search(r"(\d{1,2})\s*%\s*(?:off|discount)", t, re.I) or re.search(r"(?:flat|upto|up to)\s*(\d{1,2})\s*%", t, re.I)
    if m:
        pct = int(m.group(1))
    mrp = None
    m = re.search(r"(?:MRP|M\.R\.P\.?|worth|was|list price)\s*:?\s*(?:₹|Rs\.?|INR)?\s*([\d,]+(?:\.\d+)?)", t, re.I)
    if m:
        mrp = _num(m.group(1))
    price = None
    for m in re.finditer(r"(?:₹|Rs\.?|INR)\s*([\d,]+(?:\.\d+)?)", t, re.I):
        v = _num(m.group(1))
        if v and v != mrp:
            price = v if price is None else min(price, v)
    if price and mrp and mrp > price:
        pct = max(pct or 0, pct_off(price, mrp))
    return price, mrp, pct
