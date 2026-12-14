"""Orderly: a small order-tracking web app to measure /qa-test on. Standard library only, data lives in memory.

python app.py [--port 8770] [--bugs all|none|sort,note,...]

bugs.json describes the planted bugs. The tested agent must see neither this folder nor that file.
"""
import argparse
import csv
import datetime
import html
import io
import secrets
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, quote, urlencode, urlsplit

ALL_BUGS = {"total", "sort", "note", "confirm", "export", "approve", "search", "quantity"}
BUGS: set[str] = set()
PASSWORD = "changeme"
USERS = {f"{r}@example.com": r for r in ("viewer", "operator", "supervisor", "admin")}  # as in the qa/roles.json template
CAN = {  # role -> actions
    "viewer": set(),
    "operator": {"create", "note"},
    "supervisor": {"create", "note", "approve", "export"},
    "admin": {"create", "note", "approve", "export", "delete"},
}
STATUSES = ["Open", "Approved", "Shipped"]
COLUMNS = {"id": "Order", "customer": "Customer", "date": "Date", "status": "Status", "total": "Total"}

orders: dict[int, dict] = {}
sessions: dict[str, str] = {}


def add_order(customer: str, date: str, status: str, product: str, price: float, quantity: int, discount: int) -> int:
    oid = max(orders, default=1000) + 1
    off = price * discount / 100 * (1 if "total" in BUGS else quantity)
    orders[oid] = dict(id=oid, customer=customer, date=date, status=status, product=product, price=price, quantity=quantity,
                       discount=discount, total=round(price * quantity - off, 2), notes=[])
    return oid


def reset(bugs: set[str]) -> None:
    BUGS.clear()
    BUGS.update(bugs)
    orders.clear()
    sessions.clear()
    for row in [
        ("Maple Bakery", "2026-11-03", "Shipped", "Paper bags", 12.50, 8, 0),
        ("Northwind Cafe", "2026-11-09", "Approved", "Coffee filters", 4.20, 20, 0),
        ("O'Brien Garage", "2026-11-12", "Open", "Work gloves", 9.90, 25, 0),
        ("Harbor Books", "2026-11-17", "Open", "Gift cards", 1.75, 40, 0),
        ("Sunny Dental", "2026-11-20", "Approved", "Face masks", 95.00, 12, 0),
        ("Green Florist", "2026-11-24", "Open", "Ribbon rolls", 3.00, 3, 0),
        ("Atlas Gym", "2026-12-01", "Shipped", "Towels", 6.40, 150, 0),
        ("Pine Hotel", "2026-12-04", "Open", "Soap bars", 0.80, 600, 0),
    ]:
        add_order(*row)


def find_orders(q: dict[str, str]) -> list[dict]:
    text, status, sort = q.get("q", "").strip(), q.get("status", ""), q.get("sort", "id")
    if "search" in BUGS and "'" in text:
        raise RuntimeError("unterminated string in query")
    found = [o for o in orders.values() if text.lower() in o["customer"].lower() and status in ("", o["status"])]
    sort = sort if sort in COLUMNS else "id"
    found.sort(key=lambda o: f"{o[sort]:.2f}" if sort == "total" and "sort" in BUGS else o[sort], reverse=q.get("dir") == "desc")
    return found


def read_order_form(f: dict[str, str]) -> tuple[dict, str]:
    """The values of the New order form, and an error message or ""."""
    try:
        v = dict(customer=f.get("customer", "").strip(), product=f.get("product", "").strip(), price=float(f.get("price", "")),
                 quantity=int(f.get("quantity", "")), discount=int(f.get("discount") or 0))
    except ValueError:
        return {}, "Unit price must be a number, quantity and discount whole numbers."
    if not v["customer"] or not v["product"]:
        return v, "Enter a customer and a product."
    if not 0.01 <= v["price"] <= 100000:
        return v, "Unit price must be between 0.01 and 100000."
    if "quantity" not in BUGS and not 1 <= v["quantity"] <= 999:
        return v, "Quantity must be between 1 and 999."
    if not 0 <= v["discount"] <= 50:
        return v, "Discount must be between 0 and 50."
    return v, ""


STYLE = """body{font:16px/1.5 system-ui,sans-serif;margin:0;color:#1c2430;background:#f5f6f8}
header{display:flex;gap:24px;align-items:center;background:#1f3a5f;color:#fff;padding:12px 24px}header a{color:#fff}header form{margin-left:auto}
main{max-width:960px;margin:24px auto;padding:24px;background:#fff;border-radius:8px}table{width:100%;border-collapse:collapse;margin-top:16px}
table+.bar{margin-top:16px}th,td{text-align:left;padding:8px;border-bottom:1px solid #dde1e7}.num{text-align:right}label{display:block;margin:12px 0 4px}
.bar{display:flex;gap:12px;align-items:end;flex-wrap:wrap}input,select,textarea,button{font:inherit;padding:6px 10px}
.msg{background:#e3f3e6;padding:8px 12px;border-radius:4px}.err{background:#fbe3e3;padding:8px 12px;border-radius:4px}"""
e = html.escape


class App(BaseHTTPRequestHandler):
    def log_message(self, *args) -> None:
        pass

    def send(self, body: str | bytes, status: int = 200, ctype: str = "text/html; charset=utf-8", **headers: str) -> None:
        data = body if isinstance(body, bytes) else body.encode("utf-8")
        self.send_response(status)
        for k, v in {"Content-Type": ctype, "Content-Length": str(len(data)), "Cache-Control": "no-store", **headers}.items():
            self.send_header(k.replace("_", "-"), v)
        self.end_headers()
        self.wfile.write(data)

    def go(self, url: str, **headers: str) -> None:
        self.send("", 303, Location=url, **headers)

    def page(self, title: str, body: str, status: int = 200) -> None:
        top = ""
        if self.user:
            new = '<a href="/orders/new">New order</a>' if "create" in CAN[self.role] else ""
            top = (f'<a href="/orders">Orders</a>{new}<form method="post" action="/logout">{e(self.user)} ({self.role}) '
                   '<button>Sign out</button></form>')
        self.send(f'<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
                  f'<title>{e(title)} - Orderly</title><link rel="icon" href="data:,"><style>{STYLE}</style>'
                  f'<header><strong>Orderly</strong>{top}</header><main><h1>{e(title)}</h1>{body}</main></html>', status)

    def handle_one(self, post: bool) -> None:
        url = urlsplit(self.path)
        self.q = {k: v[-1] for k, v in parse_qs(url.query).items()}
        self.f = {}
        if post:
            raw = self.rfile.read(int(self.headers.get("Content-Length") or 0)).decode("utf-8")
            self.f = {k: v[-1] for k, v in parse_qs(raw, keep_blank_values=True).items()}
        cookie = SimpleCookie(self.headers.get("Cookie", "")).get("sid")
        self.sid = cookie.value if cookie else ""
        self.user = sessions.get(self.sid, "")
        self.role = USERS.get(self.user, "")
        try:
            self.route(post, [p for p in url.path.split("/") if p])
        except Exception as exc:  # what a framework does with an unhandled error
            self.page("Server error", f'<p class="err">Internal Server Error: {e(str(exc))}</p>', 500)

    def do_GET(self) -> None:
        self.handle_one(False)

    def do_POST(self) -> None:
        self.handle_one(True)

    def route(self, post: bool, path: list[str]) -> None:
        if path == ["login"]:
            return self.login(post)
        if not self.user:
            return self.go("/login")
        if path == ["logout"] and post:
            sessions.pop(self.sid, None)
            return self.go("/login")
        if path in ([], ["orders"]):
            return self.order_list()
        if path == ["orders", "new"]:
            return self.new_order(post) if self.allowed("create") else None
        if path == ["orders", "export"]:
            return self.export() if self.allowed("export") else None
        order = orders.get(int(path[1])) if len(path) in (2, 3) and path[0] == "orders" and path[1].isdigit() else None
        if not order:
            return self.page("Not found", "<p>This page or order does not exist.</p>", 404)
        if len(path) == 2:
            return self.details(order)
        action = path[2]
        if not post or action not in ("note", "approve", "delete"):
            return self.page("Not found", "<p>This page does not exist.</p>", 404)
        if self.allowed(action):
            getattr(self, action)(order)

    def can(self, action: str) -> bool:
        return action in CAN[self.role] or (action == "approve" and self.role == "operator" and "approve" in BUGS)

    def allowed(self, action: str) -> bool:
        if not self.can(action):
            self.page("Not allowed", "<p class='err'>Your role cannot do this.</p>", 403)
        return self.can(action)

    def login(self, post: bool) -> None:
        err = ""
        if post:
            user = self.f.get("email", "").strip().lower()
            if user in USERS and self.f.get("password") == PASSWORD:
                sid = secrets.token_hex(16)
                sessions[sid] = user
                return self.go("/orders", Set_Cookie=f"sid={sid}; Path=/; HttpOnly; SameSite=Lax")
            err = '<p class="err" role="alert">Wrong e-mail or password.</p>'
        self.user = ""
        self.page("Sign in", f'{err}<form method="post"><label for="email">E-mail</label><input id="email" name="email" type="email" required autofocus>'
                             '<label for="password">Password</label><input id="password" name="password" type="password" required> <button>Sign in</button></form>')

    def order_list(self) -> None:
        q = {k: self.q[k] for k in ("q", "status", "sort", "dir") if self.q.get(k)}
        rows = "".join(f'<tr><td><a href="/orders/{o["id"]}">{o["id"]}</a></td><td>{e(o["customer"])}</td><td>{o["date"]}</td>'
                       f'<td>{o["status"]}</td><td class="num">{o["total"]:.2f}</td></tr>' for o in find_orders(q))
        heads = ""
        for col, name in COLUMNS.items():
            on = q.get("sort", "id") == col
            desc = on and q.get("dir") != "desc"
            arrow = (" ▼" if q.get("dir") == "desc" else " ▲") if on else ""
            heads += (f'<th{" class=num" if col == "total" else ""}><a href="/orders?{e(urlencode({**q, "sort": col, "dir": "desc" if desc else "asc"}))}">'
                      f'{name}{arrow}</a></th>')
        options = "".join(f'<option value="{s}"{" selected" if q.get("status", "") == s else ""}>{s or "All"}</option>' for s in ["", *STATUSES])
        keep = "".join(f'<input type="hidden" name="{k}" value="{e(q[k])}">' for k in ("sort", "dir") if k in q)
        export = f'<a href="/orders/export?{e(urlencode(q))}">Export CSV</a>' if self.can("export") else ""
        table = f"<table><thead><tr>{heads}</tr></thead><tbody>{rows}</tbody></table>" if rows else "<p>No orders found.</p>"
        done = f'<p class="msg" role="status">{e(self.q["msg"])}</p>' if self.q.get("msg") else ""
        # "/" for the search box is left out of the manual on purpose: /qa-test should find and document it.
        self.page("Orders", f'{done}<form class="bar"><div><label for="q">Customer</label><input id="q" name="q" value="{e(q.get("q", ""))}" '
                            f'placeholder="Press / to search"></div><div><label for="status">Status</label><select id="status" name="status">{options}</select></div>'
                            f'{keep}<button>Apply</button>{export}</form>{table}'
                            '<script>addEventListener("keydown",ev=>{const q=document.getElementById("q");'
                            'if(ev.key==="/"&&ev.target!==q){ev.preventDefault();q.focus();q.select()}})</script>')

    def new_order(self, post: bool) -> None:
        err = ""
        if post:
            v, err = read_order_form(self.f)
            if not err:
                oid = add_order(v["customer"], datetime.date.today().isoformat(), "Open", v["product"], v["price"], v["quantity"], v["discount"])
                return self.go(f"/orders/{oid}?msg=" + quote("Order created."))
            err = f'<p class="err" role="alert">{err}</p>'
        fields = "".join(f'<label for="{n}">{lbl}</label><input id="{n}" name="{n}" value="{e(self.f.get(n, default))}" {attrs}>' for n, lbl, default, attrs in [
            ("customer", "Customer", "", "required"), ("product", "Product", "", "required"), ("price", "Unit price", "", 'inputmode="decimal" required'),
            ("quantity", "Quantity", "1", 'inputmode="numeric" required'), ("discount", "Discount (%)", "0", 'inputmode="numeric"')])
        self.page("New order", f'{err}<form method="post">{fields}<p><button>Create order</button> <a href="/orders">Cancel</a></p></form>')

    def details(self, o: dict) -> None:
        done = f'<p class="msg" role="status">{e(self.q["msg"])}</p>' if self.q.get("msg") else ""
        url = f'/orders/{o["id"]}'
        facts = "".join(f'<tr><th scope="row">{k}</th><td>{e(str(v))}</td></tr>' for k, v in [
            ("Customer", o["customer"]), ("Date", o["date"]), ("Status", o["status"]), ("Product", o["product"]), ("Unit price", f'{o["price"]:.2f}'),
            ("Quantity", o["quantity"]), ("Discount", f'{o["discount"]}%'), ("Total", f'{o["total"]:.2f}')])
        buttons = ""
        if self.can("approve") and o["status"] == "Open":
            buttons += f'<form method="post" action="{url}/approve"><button>Approve</button></form>'
        if self.can("delete"):
            ask = "" if "confirm" in BUGS else f""" onsubmit="return confirm('Delete order {o["id"]}? This cannot be undone.')" """
            buttons += f'<form method="post" action="{url}/delete"{ask}><button>Delete</button></form>'
        notes = "".join(f"<li>{e(text)} <small>({e(who)})</small></li>" for who, text in o["notes"])
        form = (f'<form method="post" action="{url}/note"><label for="text">New note</label><textarea id="text" name="text" rows="3" cols="50" required maxlength="500">'
                '</textarea><br><button>Save note</button></form>') if self.can("note") else ""
        self.page(f'Order {o["id"]}', f'{done}<table>{facts}</table><div class="bar">{buttons}</div><h2>Notes</h2>'
                                      f'{f"<ul>{notes}</ul>" if notes else "<p>No notes yet.</p>"}{form}<p><a href="/orders">Back to orders</a></p>')

    def note(self, o: dict) -> None:
        text = self.f.get("text", "").strip()
        if not text:
            return self.go(f'/orders/{o["id"]}')
        if "note" not in BUGS:
            o["notes"].append((self.user, text[:500]))
        self.go(f'/orders/{o["id"]}?msg=' + quote("Note saved."))

    def approve(self, o: dict) -> None:
        if o["status"] == "Open":
            o["status"] = "Approved"
        self.go(f'/orders/{o["id"]}?msg=' + quote("Order approved."))

    def delete(self, o: dict) -> None:
        orders.pop(o["id"], None)
        self.go("/orders?msg=" + quote(f'Order {o["id"]} deleted.'))

    def export(self) -> None:
        out = io.StringIO()
        w = csv.writer(out)
        w.writerow(COLUMNS.values())
        for o in find_orders({} if "export" in BUGS else self.q):
            w.writerow([o["id"], o["customer"], o["date"], o["status"], f'{o["total"]:.2f}'])
        self.send(out.getvalue().encode("utf-8-sig"), ctype="text/csv; charset=utf-8", Content_Disposition='attachment; filename="orders.csv"')


def parse_bugs(text: str) -> set[str]:
    bugs = ALL_BUGS if text == "all" else set() if text == "none" else set(text.split(","))
    if bugs - ALL_BUGS:
        raise SystemExit(f"Unknown bugs: {sorted(bugs - ALL_BUGS)}. Known: {sorted(ALL_BUGS)}")
    return bugs


def serve(port: int, bugs: set[str]) -> ThreadingHTTPServer:
    reset(bugs)
    return ThreadingHTTPServer(("127.0.0.1", port), App)


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--bugs", default="all")
    a = ap.parse_args()
    serve(a.port, parse_bugs(a.bugs)).serve_forever()
