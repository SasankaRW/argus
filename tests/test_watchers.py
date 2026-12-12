"""Watchers: reading pages and prices, what counts as a change, and a real Argus checking a local page."""

from __future__ import annotations

import importlib.util
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import argus.worker.plugins as wplugins
from argus.config import load_config
from argus.context import Argus
from argus.worker import Worker
from argus.worker.plugins import Http, PermissionDenied
from test_worker import Server, client, wait_for

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("t_watchers", ROOT / "plugins" / "watchers" / "plugin.py")
wt = importlib.util.module_from_spec(spec)
spec.loader.exec_module(wt)

SHOP = """<html><head><title>Shop</title><script>var t = 1;</script>
<script type="application/ld+json">{"@type": "Product", "name": "RTX 5080",
 "offers": {"@type": "Offer", "price": "%s", "priceCurrency": "LKR"}}</script></head>
<body><div>Now %s</div><h1>RTX 5080</h1><p>Price Rs. %s</p><p>In stock</p>
<h2>Keyboard</h2><p>Rs. 12,500</p></body></html>"""


def shop(price: str, clock: str = "10:00") -> str:
    return SHOP % (price.replace(",", ""), clock, price)


def test_page_text_and_prices():
    t = wt.page_text(shop("289,000"))
    assert "var t" not in t and "RTX 5080" in t.splitlines()
    assert wt.structured_price(shop("289,000")) == (289000.0, "LKR")
    assert wt.text_price("Price Rs. 289,000 In stock") == (289000.0, "Rs.")
    assert wt.text_price("now only $1,299.99!") == (1299.99, "$")
    assert wt.text_price("from 45 000 LKR") == (45000.0, "LKR")
    assert wt.text_price("3 items in cart") is None
    assert wt.narrow(t, "keyboard").startswith("Keyboard") and wt.narrow(t, "mouse") is None
    assert wt.fmt(289000, "LKR") == "LKR 289,000" and wt.fmt(1299.5, "$") == "$1,299.5" and wt.fmt(5, "Rs.") == "Rs 5"
    meta = ('<meta property="product:price:amount" content="45.50">'
            '<meta property="product:price:currency" content="EUR">')
    assert wt.structured_price(meta) == (45.5, "EUR")


def test_a_shared_links_note():
    assert wt.note_price("tell me when it's under Rs 250,000") == (250000.0, "")
    assert wt.note_price("RTX 5080 below $999") == (999.0, "RTX 5080")
    assert wt.note_price("RTX 5080") == (None, "RTX 5080")  # a model number is not a price


def test_what_counts():
    w = {"name": "RTX", "kind": "price", "below": None, "part": ""}
    first = wt.read(shop("289,000"), w)
    w["last"] = first
    assert wt.verdict(w, wt.read(shop("289,000", "11:00"), w)) is None  # the clock isn't a price change
    assert wt.verdict(w, wt.read(shop("279,000"), w)) == "RTX dropped to LKR 279,000 (was LKR 289,000)."
    assert wt.verdict(w, wt.read(shop("299,000"), w)) is None
    w["below"] = 280000
    assert wt.verdict(w, wt.read(shop("279,000"), w)) == "RTX is LKR 279,000, under your LKR 280,000."
    w["last"] = wt.read(shop("279,000"), w)
    assert wt.verdict(w, wt.read(shop("275,000"), w)) is None  # told once when it went under
    c = {"name": "Keyboard", "kind": "change", "part": "keyboard"}
    c["last"] = wt.read(shop("289,000"), c)
    assert wt.verdict(c, wt.read(shop("289,000", "11:00"), c)) is None  # the clock is outside the part
    page = shop("289,000").replace("Rs. 12,500", "Rs. 12,500</p><p>Back in stock")
    assert wt.verdict(c, wt.read(page, c)) == "Keyboard changed: Back in stock"


# Trimmed from jeyabookcentre.com/item/64632-dune-1 (2026-11-01): the ISBN sits on the line above the price,
# the old price is struck through after it, and "Add to cart" is still on the page while it's out of stock.
BOOK = """<html><body><h1>Dune</h1><dl>
<div><dt>ISBN</dt><dd>9780441172719</dd></div><div><dt>EAN13</dt><dd>9780441172719</dd></div></dl>
<div><span>LKR %s</span> <s>LKR 4,995.00</s> <span>Save 20 %%</span></div>
<p>%s</p><button>Add to cart</button>
<h2>You may also like</h2><p>Children of Dune</p><p>LKR 2,500.00</p><p>In stock</p></body></html>"""


def book(price: str = "3,996.00", stock: str = "Out of stock") -> str:
    return BOOK % (price, stock)


def test_a_book_page_price_is_not_its_isbn():
    w = {"name": "Dune", "kind": "price", "below": None, "part": ""}
    now = wt.read(book(), w)
    assert (now["price"], now["cur"]) == (3996.0, "LKR")
    assert wt.text_price("ISBN 9780441172719\nLKR 3,996.00") == (3996.0, "LKR")
    assert wt.text_price("EAN13 9780441172719 LKR") is None  # a barcode is never a price
    assert wt.text_price("Rs 1,250\n2 LKR") == (1250.0, "Rs")  # number and currency must share a line


def test_in_stock_or_not():
    w = {"name": "Dune", "kind": "price", "below": None, "part": ""}
    assert wt.read(book(), w)["stock"] == "out"  # "Out of stock" wins over the Add to cart button
    assert wt.read(book(stock="In stock"), w)["stock"] == "in"
    assert wt.read(shop("289,000"), w)["stock"] == "in"
    ld = ('<script type="application/ld+json">{"@type": "Product", "offers": {"price": "10",'
          ' "availability": "https://schema.org/OutOfStock"}}</script>')
    assert wt.structured_stock(ld) == "out"
    assert wt.structured_stock('<meta property="og:availability" content="instock">') == "in"
    assert wt.structured_stock("<p>nothing</p>") is None

    w["last"] = wt.read(book(), w)
    assert wt.verdict(w, wt.read(book(), w)) is None
    assert wt.verdict(w, wt.read(book(stock="In stock"), w)) == "Dune is back in stock at LKR 3,996."
    w["last"] = wt.read(book(stock="In stock"), w)
    assert wt.verdict(w, wt.read(book(), w)) == "Dune is out of stock now."
    assert wt.verdict(w, wt.read(book(price="3,500.00", stock="In stock"), w)) == \
        "Dune dropped to LKR 3,500 (was LKR 3,996)."


def test_a_name_that_turns_local_on_connect_is_refused(monkeypatch):
    """DNS rebinding: the name checks out as public, but the connection lands on this machine."""
    page = Page()
    h = Http("watchers", ["*"], lambda *a: None, is_public=lambda host: True)
    with pytest.raises(PermissionDenied, match="not a public address"):
        h.request("GET", page.url)


def test_star_means_public_websites_only():
    h = Http("watchers", ["*"], lambda *a: None, is_public=lambda host: host == "shop.example.com")
    assert h._check("https://shop.example.com/x")
    for bad in ("http://192.168.1.1/", "http://localhost:8600/", "file:///etc/passwd", "http://sas-pc/"):
        with pytest.raises(PermissionDenied, match="public websites"):
            h._check(bad)
    assert not wplugins.public_host("127.0.0.1") and not wplugins.public_host("10.0.0.5")
    assert not wplugins.public_host("100.101.102.103")  # the tailnet
    with pytest.raises(PermissionDenied, match="permissions.network"):
        Http("homelab", ["localhost"], lambda *a: None)._check("https://example.com/")


class Page:
    def __init__(self):
        self.body = shop("289,000")
        me = self

        class H(BaseHTTPRequestHandler):
            def do_GET(self):
                data = me.body.encode()
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *a):
                pass

        self.srv = ThreadingHTTPServer(("127.0.0.1", 0), H)
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.srv.server_address[1]}/rtx"


def test_watch_by_talking_then_the_check_tells_the_phone(tmp_path, monkeypatch):
    monkeypatch.setattr(wplugins, "public_host", lambda host: True)  # the test page is local
    monkeypatch.setattr(wplugins, "public_address", lambda ip: True)
    page = Page()
    (tmp_path / "argus.yaml").write_text(
        "logging:\n  file: null\njobs:\n  watchdog_interval_seconds: 0.1\n"
        f"plugins:\n  dirs: ['{(ROOT / 'plugins').as_posix()}']\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    argus = Argus(load_config(tmp_path / "argus.yaml"))
    with Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "laptop", capabilities=["cpu"], watch_folders=False)
        w.register()
        assert "watchers" in w.plugins, w.plugin_errors

        def call(workflow, **inp):
            job = cl.post("/jobs", {"plugin": "watchers", "workflow": workflow, "input": inp})
            w.run_once(wait=1)
            j = wait_for(lambda: (x := cl.get(f"/jobs/{job['id']}"))["state"] in ("succeeded", "dead") and x)
            return j

        added = call("add", url=page.url, kind="price", below=280000, name="RTX 5080")["result"]
        assert added["say"] == ("Watching RTX 5080: it's LKR 289,000 now (in stock); "
                                "I'll tell you when it's under LKR 280,000.")
        bad = call("add", url=page.url, kind="price", part="mouse")
        assert bad["state"] == "dead" and "mouse" in bad["error"]
        page.body = shop("279,000")
        r = call("check")["result"]
        assert r == {"checked": 1, "told": ["RTX 5080 is LKR 279,000, under your LKR 280,000."], "problems": []}
        msgs = argus.store.read_sync(lambda c: [json.loads(x[0]) for x in c.execute("SELECT payload FROM outbox")])
        tell = [m for m in msgs if m.get("title") == "Watcher: RTX 5080"]
        assert len(tell) == 1 and tell[0]["priority"] >= 4 and tell[0].get("click") == page.url
        assert tell[0]["tags"] == ["eyes"]
        evs = argus.store.read_sync(lambda c: [json.loads(x[0]) for x in c.execute(
            "SELECT data FROM events WHERE kind = 'notify.queued'")])
        assert evs[-1] == {"title": "Watcher: RTX 5080", "priority": 4, "tags": ["eyes"],
                           "text": "RTX 5080 is LKR 279,000, under your LKR 280,000."}
        listed = call("list")["result"]["watches"]
        assert listed[0]["price"] == "LKR 279,000" and listed[0]["tell_under"] == "LKR 280,000"
        assert call("check")["result"]["told"] == []  # told once
        assert call("remove", name="rtx")["result"] == {"stopped": "RTX 5080"}
        shared = call("add", url=page.url, title="Keyboard deal", note="Keyboard under 13,000")["result"]
        assert shared["say"] == "Watching Keyboard deal: it's Rs 12,500 now; I'll tell you when it's under Rs 13,000."
        assert call("remove", name="keyboard deal")["result"] == {"stopped": "Keyboard deal"}
        assert call("list")["result"]["watches"] == []


def test_wishlist_watch_alerts_are_tagged():
    assert wt.alert_tags({"name": "Wishlist: Dune book"}) == ["eyes", "wishlist"]
    assert wt.alert_tags({"name": "Wishlist: Dune book · jumpbooks.lk"}) == ["eyes", "wishlist"]
    assert wt.alert_tags({"name": "Dune book on x.lk"}) == ["eyes"]


def test_a_misread_price_is_not_a_sale():
    w = {"name": "Dune", "kind": "price", "below": None, "part": "",
         "last": {"found": True, "price": 9780441172719.0, "cur": "LKR"}}  # what the old reader took from the ISBN
    assert wt.verdict(w, wt.read(book(stock="Out of stock"), w)) is None  # no "dropped to LKR 3,996" alert


def test_a_shop_that_hides_the_price_when_sold_out():
    page = "<html><body><h1>Dune</h1><p>Sold out</p><button>Notify me</button><p>Rs 2,000 bookmark</p></body></html>"
    narrowed = wt.read(page, {"name": "Dune", "kind": "price", "part": "Dune"})
    assert narrowed["stock"] == "out"
    whole = wt.read("<html><body><p>Sold out</p></body></html>", {"name": "x", "kind": "price", "part": ""})
    assert "stock" not in whole and "price" not in whole  # a whole page without a price says nothing about stock


def test_a_wishlist_alert_updates_life_hub_at_once(monkeypatch):
    """A restock seen by Watchers reaches Life Hub in the same minute (advisor.prices), not up to 6 hours later."""
    class Store(dict):
        def set(self, k, v):
            self[k] = v

    class Ctx:
        dry_run = False

        def __init__(self, watches):
            self.store, self.tools, self.notes = Store(watches=watches), [], []

        def step(self, _name, fn, *a):
            return fn(*a)

        def notify(self, *a, **k):
            self.notes.append(a)

        def tool(self, name, args=None):
            self.tools.append((name, args))
            return {"job_id": "j"}

    monkeypatch.setattr(wt, "fetch", lambda ctx, url: "page")
    w = {"name": "Wishlist: Dune book", "url": "https://x.lk/dune", "kind": "price",
         "last": {"found": True, "stock": "out", "price": 4495.5, "cur": "LKR"}}
    monkeypatch.setattr(wt, "read", lambda markup, w: {"found": True, "stock": "in", "price": 4495.5, "cur": "LKR",
                                                       "text": "", "hash": "h"})
    ctx = Ctx({"Wishlist: Dune book": dict(w)})
    wt.check.__wrapped__(ctx) if hasattr(wt.check, "__wrapped__") else wt.check(ctx)
    assert ctx.tools == [("run_button", {"id": "run:advisor:prices"})]
    other = Ctx({"RTX": {**w, "name": "RTX"}})
    wt.check.__wrapped__(other) if hasattr(wt.check, "__wrapped__") else wt.check(other)
    assert other.notes and other.tools == []  # not a wishlist watch: Life Hub isn't asked


def test_a_check_by_hand_updates_life_hub_even_when_nothing_changed(monkeypatch):
    """"Check my watches now" with the same prices still gives Life Hub every price (its "checked" times)."""
    class Store(dict):
        def set(self, k, v):
            self[k] = v

    class Ctx:
        dry_run = False

        def __init__(self, watches):
            self.store, self.tools, self.notes = Store(watches=watches), [], []

        def step(self, _name, fn, *a):
            return fn(*a)

        def notify(self, *a, **k):
            self.notes.append(a)

        def tool(self, name, args=None):
            self.tools.append((name, args))
            return {"job_id": "j"}

    same = {"found": True, "stock": "in", "price": 34990.0, "cur": "LKR", "text": "", "hash": "h"}
    monkeypatch.setattr(wt, "fetch", lambda ctx, url: "page")
    monkeypatch.setattr(wt, "read", lambda markup, w: dict(same))
    w = {"name": "Wishlist: Chair · chair.lk", "url": "https://chair.lk/c", "kind": "price", "last": dict(same)}
    ctx = Ctx({w["name"]: dict(w)})
    r = wt.check.__wrapped__(ctx) if hasattr(wt.check, "__wrapped__") else wt.check(ctx)
    assert r["told"] == [] and ctx.notes == []  # the phone isn't told: nothing changed
    assert ctx.tools == [("run_button", {"id": "run:advisor:prices"})]  # but Life Hub is updated


def test_two_pages_of_one_shop_get_their_own_watches():
    """Two links from delmegeinterior.com on one wishlist item used to share a name, so each replaced the other."""
    a, b = "https://delmege.lk/grey-chair", "https://delmege.lk/mesh-chair"
    all_ = {"Wishlist: Chair · delmege.lk": {"url": a}}
    assert wt.free_name(all_, "Wishlist: Chair · delmege.lk", a) == "Wishlist: Chair · delmege.lk"  # same page
    assert wt.free_name(all_, "Wishlist: Chair · delmege.lk", b) == "Wishlist: Chair · delmege.lk 2"
    all_["Wishlist: Chair · delmege.lk 2"] = {"url": b}
    assert wt.free_name(all_, "Wishlist: Chair · delmege.lk", b) == "Wishlist: Chair · delmege.lk 2"  # stays
    assert wt.free_name(all_, "Wishlist: Chair · delmege.lk", "https://delmege.lk/third") == \
        "Wishlist: Chair · delmege.lk 3"
    long = "x" * 60
    assert len(wt.free_name({long: {"url": a}}, long, b)) == 60


class PeekCtx:
    """Just enough of a plugin's context for peek: input, steps, and a store/notify/tool that must stay untouched."""
    dry_run = False

    def __init__(self, url):
        self.input, self.calls = {"url": url}, []

    def step(self, _name, fn, *a):
        return fn(*a)

    def __getattr__(self, name):  # store, notify, tool: peek must not touch any of them
        self.calls.append(name)
        raise AssertionError(f"peek used ctx.{name}")


def _peek(monkeypatch, url, markup):
    monkeypatch.setattr(wt, "fetch", lambda ctx, u: markup)
    ctx = PeekCtx(url)
    return wt.peek(ctx) if not hasattr(wt.peek, "__wrapped__") else wt.peek.__wrapped__(ctx), ctx


def test_peek_reads_the_title_from_og_title_then_title(monkeypatch):
    og = ('<html><head><title>Shop | home</title><meta property="og:title" content="RTX &amp; 5080  card">'
          '</head><body>x</body></html>')
    assert _peek(monkeypatch, "https://www.shop.lk/rtx", og)[0]["title"] == "RTX & 5080 card"
    assert _peek(monkeypatch, "https://shop.lk/rtx", shop("289,000"))[0]["title"] == "Shop"
    flipped = '<meta content="Dune" property="og:title"><title>x</title>'
    assert wt.page_title(flipped) == "Dune"
    assert wt.page_title("<title>" + "a" * 300 + "</title>") == "a" * 200
    assert wt.page_title("<html></html>") is None


def test_peek_reads_price_currency_and_stock_like_a_watch(monkeypatch):
    got, ctx = _peek(monkeypatch, "https://www.shop.lk/rtx", shop("289,000"))
    seen = wt.read(shop("289,000"), {"kind": "price", "part": ""})
    assert got == {"title": "Shop", "price": seen["price"], "currency": seen["cur"], "in_stock": True,
                   "shop": "shop.lk"}
    assert got["price"] == 289000.0 and got["currency"] == "LKR"
    out = shop("289,000").replace("In stock", "Sold out")
    assert _peek(monkeypatch, "https://shop.lk/rtx", out)[0]["in_stock"] is False
    nothing = _peek(monkeypatch, "shop.lk/about", "<html><body>Hello</body></html>")[0]
    assert nothing == {"title": None, "price": None, "currency": None, "in_stock": None, "shop": "shop.lk"}
    assert ctx.calls == []  # no watch saved, nobody told, Life Hub not called


def test_peek_refuses_a_bad_address_and_fails_cleanly_when_the_page_is_down(monkeypatch):
    for bad in ("", "not a link", "ftp://x.lk/a", "http://"):
        with pytest.raises(wt.PermanentError, match="web address"):
            _peek(monkeypatch, bad, "")

    def down(ctx, url):
        raise wt.PermanentError("the page answered HTTP 503")

    monkeypatch.setattr(wt, "fetch", down)
    with pytest.raises(wt.PermanentError, match="503"):
        wt.peek(PeekCtx("https://shop.lk/x"))


def test_peek_through_the_jobs_api_saves_no_watch(tmp_path, monkeypatch):
    monkeypatch.setattr(wplugins, "public_host", lambda host: True)
    monkeypatch.setattr(wplugins, "public_address", lambda ip: True)
    page = Page()
    (tmp_path / "argus.yaml").write_text(
        "logging:\n  file: null\njobs:\n  watchdog_interval_seconds: 0.1\n"
        f"plugins:\n  dirs: ['{(ROOT / 'plugins').as_posix()}']\n", encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    argus = Argus(load_config(tmp_path / "argus.yaml"))
    with Server(argus.open()) as srv:
        cl = client(srv.url)
        w = Worker(cl, "laptop", capabilities=["cpu"], watch_folders=False)
        w.register()

        def call(workflow, **inp):
            job = cl.post("/jobs", {"plugin": "watchers", "workflow": workflow, "priority": 90, "input": inp})
            w.run_once(wait=1)
            return wait_for(lambda: (x := cl.get(f"/jobs/{job['id']}"))["state"] in ("succeeded", "dead") and x)

        j = call("peek", url=page.url)
        assert j["state"] == "succeeded", j
        assert j["result"]["title"] == "Shop" and j["result"]["price"] == 289000.0
        assert j["result"]["currency"] == "LKR" and j["result"]["in_stock"] is True
        assert call("list")["result"]["watches"] == []  # nothing saved
        assert argus.store.read_sync(lambda c: c.execute("SELECT count(*) FROM outbox").fetchone()[0]) == 0
        bad = call("peek", url="ftp://x.lk/a")
        assert bad["state"] == "dead" and "web address" in bad["error"]
