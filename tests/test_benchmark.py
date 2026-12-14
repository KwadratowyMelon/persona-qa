"""Each planted bug of benchmark/app.py is there when switched on, and gone when not. Run: python tests/test_benchmark.py"""
import http.cookiejar
import json
import re
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT / "benchmark"), str(ROOT / "skills/qa-init/assets/qa")]
import app  # noqa: E402
import qa_cli  # noqa: E402

srv = app.serve(0, set())
threading.Thread(target=srv.serve_forever, daemon=True).start()


def sign_in(role: str):
    """-> call(path, **form) that returns (status, body); with form fields it is a POST."""
    opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))

    def call(path: str, **form) -> tuple[int, str]:
        data = urllib.parse.urlencode(form).encode() if form else None
        try:
            with opener.open(f"http://127.0.0.1:{srv.server_port}{path}", data, timeout=10) as r:
                return r.status, r.read().decode("utf-8")
        except urllib.error.HTTPError as err:
            return err.code, err.read().decode("utf-8")

    assert call("/login", email=f"{role}@example.com", password=app.PASSWORD)[0] == 200
    return call


def order(**over) -> dict:
    return {"customer": "Test", "product": "Pens", "price": "10", "quantity": "5", "discount": "20", **over}


def ids(csv_text: str) -> list[str]:
    return [line.split(",")[0] for line in csv_text.splitlines()[1:]]


def total() -> bool:
    return '<td>40.00</td>' in sign_in("operator")("/orders/new", **order())[1]


def sort() -> bool:
    totals = [float(t) for t in re.findall(r'<td class="num">([\d.]+)</td>', sign_in("admin")("/orders?sort=total")[1])]
    return totals == sorted(totals)


def note() -> bool:
    call = sign_in("operator")
    assert "Note saved." in call("/orders/1003/note", text="Ring the bell")[1]
    return "Ring the bell" in sign_in("viewer")("/orders/1003")[1]


def confirm() -> bool:
    return "confirm('Delete order 1003?" in sign_in("admin")("/orders/1003")[1]


def export() -> bool:
    return ids(sign_in("supervisor")("/orders/export?status=Approved")[1]) == ["1002", "1005"]


def approve() -> bool:
    call = sign_in("operator")
    return "Approve</button>" not in call("/orders/1003")[1] and call("/orders/1003/approve", x="1")[0] == 403


def search() -> bool:
    status, body = sign_in("viewer")("/orders?q=o%27brien")
    return status == 200 and "O&#x27;Brien Garage" in body


def quantity() -> bool:
    call = sign_in("operator")
    return all("between 1 and 999" in call("/orders/new", **order(quantity=n))[1] for n in ("0", "-3", "1000"))


def test_every_bug_can_be_switched_on_and_off() -> None:
    bugs = [b["id"] for b in json.loads((ROOT / "benchmark/bugs.json").read_text(encoding="utf-8"))]
    assert set(bugs) == app.ALL_BUGS
    for name in bugs:
        for on in (set(), {name}, app.ALL_BUGS - {name}, app.ALL_BUGS):
            app.reset(on)
            assert globals()[name]() == (name not in on), f"{name} with {sorted(on)}"


def test_roles_can_do_what_the_manual_says() -> None:
    for role, can in app.CAN.items():
        for action, path in (("create", "/orders/new"), ("note", "/orders/1003/note"), ("approve", "/orders/1003/approve"),
                             ("export", "/orders/export"), ("delete", "/orders/1003/delete")):
            app.reset(set())
            form = {} if action == "export" else order() if action == "create" else {"text": "hi"}
            assert (sign_in(role)(path, **form)[0] == 200) == (action in can), (role, action)


def test_use_cases_point_at_real_manual_sections() -> None:
    manual = (ROOT / "benchmark/manual/orders.md").read_text(encoding="utf-8")
    titles = {s["section_number"]: s["section_title"] for s in qa_cli.split_markdown_into_leaf_sections("Orders", "p", 1, manual)}
    cases = json.loads((ROOT / "benchmark/usecases.json").read_text(encoding="utf-8"))
    for uc in cases:
        assert titles.get(uc["section_number"]) == uc["section_title"], (uc["id"], titles)
    assert {b["use_case"] for b in json.loads((ROOT / "benchmark/bugs.json").read_text(encoding="utf-8"))} <= {uc["id"] for uc in cases}


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
