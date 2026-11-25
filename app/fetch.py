"""Fetching pages politely: a browser-like request, cookies kept per site, gzip, and a gap between two requests
to the same site so no shop is hammered."""
import gzip
import http.cookiejar
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib

UA = ("Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) "
      "Chrome/130.0.0.0 Safari/537.36")
GAP = 6.0                      # seconds between two requests to the same site
_jar = http.cookiejar.CookieJar()
_opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(_jar))
_last = {}
_locks = {}
_glock = threading.Lock()


class FetchError(Exception):
    pass


def _host_lock(host):
    with _glock:
        return _locks.setdefault(host, threading.Lock())


def get(url, accept="text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8", timeout=25, gap=None):
    """The page's text. Waits its turn for the site. Raises FetchError with a plain reason."""
    host = urllib.parse.urlsplit(url).hostname or ""
    with _host_lock(host):
        wait = (gap if gap is not None else GAP) - (time.time() - _last.get(host, 0))
        if wait > 0:
            time.sleep(wait)
        req = urllib.request.Request(url, headers={
            "User-Agent": UA, "Accept": accept, "Accept-Language": "en-IN,en;q=0.9,hi;q=0.6",
            "Accept-Encoding": "gzip, deflate", "Cache-Control": "no-cache", "Upgrade-Insecure-Requests": "1"})
        try:
            with _opener.open(req, timeout=timeout) as r:
                raw = r.read(8 * 1024 * 1024)
                enc = (r.headers.get("Content-Encoding") or "").lower()
                ctype = r.headers.get("Content-Type") or ""
        except urllib.error.HTTPError as e:
            raise FetchError({403: "the site refused (403): it may be blocking automated visits",
                              404: "page not found (404)", 429: "too many requests (429): the site asked to slow down",
                              503: "the site is busy or blocking (503)"}.get(e.code, f"the site answered {e.code}"))
        except urllib.error.URLError as e:
            raise FetchError(f"couldn't reach the site ({e.reason})")
        except (TimeoutError, OSError) as e:
            raise FetchError(f"couldn't reach the site ({e})")
        finally:
            _last[host] = time.time()
    try:
        if enc == "gzip" or raw[:2] == b"\x1f\x8b":
            raw = gzip.decompress(raw)
        elif enc == "deflate":
            raw = zlib.decompress(raw, -zlib.MAX_WBITS)
    except (OSError, zlib.error):
        pass
    charset = "utf-8"
    if "charset=" in ctype:
        charset = ctype.split("charset=")[-1].split(";")[0].strip() or "utf-8"
    try:
        return raw.decode(charset, "replace")
    except LookupError:
        return raw.decode("utf-8", "replace")
