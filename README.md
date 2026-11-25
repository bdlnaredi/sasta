# Sasta

A self-hosted deal finder for Indian shopping sites. Sasta runs on your own server and hunts round the clock for deals you can't resist: **40% off or better** (you choose the figure).

- **Deals:** every few hours it searches each shop for everything on your hunt list, sorted or filtered by discount where the shop allows it, and keeps what's at least your minimum % off. Every few minutes it also reads deal-community feeds (RSS), where loot deals are posted within minutes.
- **Real deals, not fake MRPs:** it keeps each product's price over time. A deal shows its usual price, and whether this is the lowest seen. A product that's at "75% off" every day is flagged as its everyday price.
- **Alerts:** any real deal at your "can't resist" % (70% to start with), and deals matching your own words ("air fryer" up to ₹3,000), go to Telegram and/or [ntfy](https://ntfy.sh).
- **Compare:** one product's price on every shop right now, cheapest first.
- **Watch:** paste a product link; Sasta checks its price and tells you when it drops or reaches your target.
- **Shops:** Amazon, Flipkart, Myntra, Ajio, Meesho, Tata CLiQ, Croma, Reliance Digital, JioMart, BigBasket, Blinkit, Zepto. You can add any other shop with its search address, and each shop has a **Test** button that shows exactly what Sasta reads from it.

Sasta reads the product data shops publish in their pages (schema.org product data, the data embedded for their own apps, Amazon's result cards), so most shops work without any setup. Shops change their pages and some block automated visits; the Test button and the shop's status show when one stops working. It visits each shop gently: a few seconds between pages, a hunt every few hours.

## Install on Unraid

Add the template `unraid/sasta.xml` (or search Community Apps if it's listed), or run:

```
docker run -d --name sasta -p 8787:8787 -v /mnt/user/appdata/sasta:/data --restart unless-stopped ghcr.io/bdlnaredi/sasta:latest
```

Open `http://your-server:8787`, choose a password, and the first hunt starts by itself. Install it on your phone from the browser's menu (Add to Home screen).

**Alerts on your phone:** in Settings, either
- **Telegram:** message @BotFather, send `/newbot`, paste the token; send any message to your new bot, get your chat ID from @userinfobot, paste it; or
- **ntfy:** install the ntfy app, subscribe to a topic name only you know, and paste `https://ntfy.sh/<that-name>`.

## Run without Docker

```
DATA_DIR=./data python3 app/main.py
```

Python 3.10 or newer; no other packages.

## Tests

```
python3 -m unittest discover -s tests -v
```

`tests/fake_shop.py` is a pretend shop (made-up products, real shops' page layouts) for trying the whole app without the internet.
