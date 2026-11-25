"""The product reader on pages shaped like the shops' own (made up products, real page structure)."""
import json
import os
import sys
import unittest

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app"))
import extract  # noqa: E402

AMAZON = '''<div data-component-type="s-search-result" data-asin="B0TEST0001"><div><h2 aria-label="boAt Airdopes 141"><a href="/boAt-Airdopes-141/dp/B0TEST0001/ref=sr_1_1?keywords=earbuds"><span>boAt Airdopes 141 Bluetooth TWS Earbuds</span></a></h2>
<img class="s-image" src="https://m.media-amazon.com/images/I/test.jpg">
<span class="a-price" data-a-size="xl"><span class="a-offscreen">₹1,099</span><span aria-hidden="true">1,099</span></span>
<span class="a-price a-text-price" data-a-strike="true"><span class="a-offscreen">₹4,490</span></span></div></div>
<div data-component-type="s-search-result" data-asin="B0TEST0002"><h2><span>Noise Buds VS104</span></h2><a href="/dp/B0TEST0002?th=1"></a>
<span class="a-price"><span class="a-offscreen">₹999</span></span></div>'''

FLIPKART = '<script>window.__INITIAL_STATE__ = ' + json.dumps({"pageDataV4": {"page": {"data": {"10003": [{"widget": {"data": {"products": [
    {"productInfo": {"value": {"titles": {"title": "x"}, "title": "Prestige Electric Kettle 1.5 L", "pricing": {"finalPrice": {"value": 699}, "mrp": {"value": 1795}},
     "smartUrl": "https://www.flipkart.com/prestige-kettle/p/itm123", "media": {"images": [{"url": "https://rukminim2.flixcart.com/k.jpeg"}]}}}},
    {"productInfo": {"value": {"title": "Pigeon Kettle", "pricing": {"finalPrice": {"value": 499}, "mrp": {"value": 1295}}, "smartUrl": "/pigeon/p/itm9"}}}]}}}]}}}}) + ';</script>'

MYNTRA = '<script>window.__myx = ' + json.dumps({"searchData": {"results": {"products": [
    {"productName": "Roadster Men Black Jacket", "price": 1049, "mrp": 3499, "discount": 2450, "landingPageUrl": "jackets/roadster/123/buy",
     "searchImage": "http://assets.myntassets.com/a.jpg"}]}}}) + '</script>'

NEXT = '<script id="__NEXT_DATA__" type="application/json">' + json.dumps({"props": {"pageProps": {"products": [
    {"name": "Fortune Sunflower Oil 1 L", "mrp": 210, "sp": 155, "url": "/pd/123", "images": ["https://img/x.jpg"]},
    {"name": "Kurti set", "discountPercentage": 60, "price": 400, "slug": "kurti-set/p/9"}]}}}) + '</script>'

LD = '''<script type="application/ld+json">{"@context":"https://schema.org","@type":"Product","name":"Sony WH-1000XM5",
"image":["https://x/s.jpg"],"offers":{"@type":"Offer","price":"19990","priceCurrency":"INR","url":"https://shop/sony",
"priceSpecification":[{"@type":"UnitPriceSpecification","priceType":"https://schema.org/ListPrice","price":34990}]}}</script>'''

DEAL_TITLES = [("boAt Airdopes 141 at Rs 899 (MRP Rs 4,490)", 899, 4490, 80), ("Flat 60% off on kurtis", None, None, 60),
               ("Prestige kettle ₹699 only, worth ₹1,795", 699, 1795, 61)]


class T(unittest.TestCase):
    def test_amazon(self):
        r = extract.products(AMAZON, "https://www.amazon.in/s?k=earbuds")
        self.assertEqual(len(r), 2)
        self.assertEqual((r[0]["price"], r[0]["mrp"], r[0]["pct"]), (1099, 4490, 76))
        self.assertEqual(r[0]["url"], "https://www.amazon.in/dp/B0TEST0001")
        self.assertIn("Airdopes", r[0]["title"])
        self.assertEqual(r[1]["mrp"], None)
        self.assertEqual(r[1]["url"], "https://www.amazon.in/dp/B0TEST0002")

    def test_flipkart(self):
        r = extract.products(FLIPKART, "https://www.flipkart.com/search?q=kettle")
        self.assertEqual([(p["title"], p["price"], p["mrp"], p["pct"]) for p in r],
                         [("Prestige Electric Kettle 1.5 L", 699, 1795, 61), ("Pigeon Kettle", 499, 1295, 61)])
        self.assertEqual(r[1]["url"], "https://www.flipkart.com/pigeon/p/itm9")

    def test_myntra(self):
        r = extract.products(MYNTRA, "https://www.myntra.com/jackets")
        self.assertEqual((r[0]["price"], r[0]["mrp"], r[0]["pct"]), (1049, 3499, 70))
        self.assertEqual(r[0]["url"], "https://www.myntra.com/jackets/roadster/123/buy")

    def test_next(self):
        r = extract.products(NEXT, "https://www.bigbasket.com/ps/?q=oil")
        self.assertEqual((r[0]["price"], r[0]["mrp"], r[0]["pct"]), (155, 210, 26))
        self.assertEqual((r[1]["price"], r[1]["mrp"], r[1]["pct"]), (400, 1000, 60))

    def test_ld_product_page(self):
        p = extract.product(LD, "https://shop/sony")
        self.assertEqual((p["price"], p["mrp"], p["pct"]), (19990, 34990, 43))

    def test_amazon_product_page(self):
        page = '''<span id="productTitle" class="a-size-large"> Philips Air Fryer HD9200 </span><div id="corePriceDisplay_desktop_feature_div"><div><div>
        <span class="a-price aok-align-center reinventPricePriceToPayMargin priceToPay"><span class="a-offscreen">₹5,999</span></span>
        <span>M.R.P.: <span class="a-price a-text-price" data-a-strike="true"><span class="a-offscreen">₹9,995</span></span></span></div></div></div>
        <meta property="og:image" content="https://img/af.jpg">'''
        p = extract.product(page, "https://www.amazon.in/dp/B0AF")
        self.assertEqual((p["title"], p["price"], p["mrp"], p["pct"]), ("Philips Air Fryer HD9200", 5999, 9995, 40))

    def test_deal_titles(self):
        for t, price, mrp, pct in DEAL_TITLES:
            self.assertEqual(extract.from_text(t), (price, mrp, pct), t)


if __name__ == "__main__":
    unittest.main()


class Usual(unittest.TestCase):
    def test_usual_price(self):
        import hunter
        day, now = 86400, 100 * 86400
        self.assertIsNone(hunter.usual_price([(now - 3 * day, 999)], now))                 # seen 3 days: unknown
        self.assertEqual(hunter.usual_price([(now - 30 * day, 999)], now), 999)            # same price a month
        # 1,499 for 25 days, then 999 for the last 2: usually 1,499, so 999 is a real deal
        u = hunter.usual_price([(now - 27 * day, 1499), (now - 2 * day, 999)], now)
        self.assertEqual(u, 1499)
        self.assertTrue(hunter.is_real({"price": 999, "usual": u}))
        self.assertFalse(hunter.is_real({"price": 999, "usual": 999}))                     # everyday "75% off"
        self.assertTrue(hunter.is_real({"price": 999, "usual": None}))
