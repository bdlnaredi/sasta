"""The shops Sasta knows out of the box, and how to search each for deals (sorted or filtered by discount where the
shop allows it). More can be added in the app: a name and the shop's search address with {q} for the words."""
import urllib.parse

# id: (name, kind, search address, note)
BUILTIN = {
    "amazon": ("Amazon", "general", "https://www.amazon.in/s?k={q}&pct-off=40-", ""),
    "flipkart": ("Flipkart", "general", "https://www.flipkart.com/search?q={q}&sort=relevance&p%5B%5D=facets.discount_range_v1%255B%255D%3D40%2525%2Bor%2Bmore", ""),
    "myntra": ("Myntra", "fashion", "https://www.myntra.com/{slug}?rawQuery={q}&sort=discount", ""),
    "ajio": ("Ajio", "fashion", "https://www.ajio.com/search/?text={q}&sortBy=discount-desc", ""),
    "meesho": ("Meesho", "fashion", "https://www.meesho.com/search?q={q}", ""),
    "tatacliq": ("Tata CLiQ", "electronics", "https://www.tatacliq.com/search/?searchCategory=all&text={q}", ""),
    "croma": ("Croma", "electronics", "https://www.croma.com/searchB?q={q}%3Arelevance", ""),
    "reliancedigital": ("Reliance Digital", "electronics", "https://www.reliancedigital.in/search?q={q}", ""),
    "jiomart": ("JioMart", "grocery", "https://www.jiomart.com/search/{q}", ""),
    "bigbasket": ("BigBasket", "grocery", "https://www.bigbasket.com/ps/?q={q}", ""),
    "blinkit": ("Blinkit", "grocery", "https://blinkit.com/s/?q={q}", "Prices depend on your area; the site may show nothing without a location."),
    "zepto": ("Zepto", "grocery", "https://www.zeptonow.com/search?query={q}", "Prices depend on your area; the site may show nothing without a location."),
}

KINDS = {"general": "Everything", "fashion": "Fashion", "electronics": "Electronics", "grocery": "Grocery"}

# what the hunter looks for, out of the box (the app lets you change these)
HUNTS = [
    ("earbuds", "general,electronics"), ("headphones", "general,electronics"), ("smartwatch", "general,electronics"),
    ("power bank", "general,electronics"), ("bluetooth speaker", "general,electronics"), ("trimmer", "general,electronics"),
    ("air fryer", "general,electronics"), ("mixer grinder", "general,electronics"), ("pressure cooker", "general"),
    ("backpack", "general,fashion"), ("sports shoes", "general,fashion"), ("t-shirt", "fashion"), ("jeans", "fashion"),
    ("kurta", "fashion"), ("watch", "general,fashion"), ("perfume", "general,fashion"),
    ("dry fruits", "grocery"), ("cooking oil", "grocery"), ("chocolates", "grocery"), ("detergent", "grocery"), ("tea", "grocery"),
]


def search_url(template, q):
    slug = "-".join(w for w in "".join(c if c.isalnum() else " " for c in q.lower()).split())
    return template.replace("{q}", urllib.parse.quote_plus(q)).replace("{slug}", slug or "search")


def site_for_url(url, sites):
    """Which shop a product link belongs to (by its web address)."""
    host = (urllib.parse.urlsplit(url).hostname or "").lower()
    if host.startswith("www."):
        host = host[4:]
    for s in sites:
        h = (urllib.parse.urlsplit(s["search_url"]).hostname or "").lower()
        if h.startswith("www."):
            h = h[4:]
        if h and (host == h or host.endswith("." + h) or h.endswith("." + host)):
            return s["id"]
    short = {"amzn.in": "amazon", "amzn.to": "amazon", "fkrt.it": "flipkart", "dl.flipkart.com": "flipkart", "myntr.it": "myntra"}
    return short.get(host, host or "web")


def plain(template):
    """A shop's normal search address, without the discount sorting or filter (for comparing one product)."""
    import re
    t = template.replace("&pct-off=40-", "").replace("&sort=discount", "").replace("&sortBy=discount-desc", "")
    t = re.sub(r"&p%5B%5D=facets\.discount_range[^&]*", "", t)
    return t
