"""Regression checks for qa_cli.py. Run: python tests/test_qa_cli.py (no dependencies)."""
import contextlib
import http.server
import io
import json
import os
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "skills/qa-init/assets/qa"))
import qa_cli as q  # noqa: E402


def use_tmp_repo() -> Path:
    root = Path(tempfile.mkdtemp(prefix="C# app "))  # a space and a "#": both have broken something before
    (root / "qa").mkdir()
    q.REPO_ROOT, q.QA_DIR = root, root / "qa"
    q.CONFIG_FILE, q.ROLES_FILE = q.QA_DIR / "qa.config.json", q.QA_DIR / "roles.json"
    q.USECASES_DIR, q.USECASES_MD_DIR = q.QA_DIR / "usecases", q.QA_DIR / "usecases_md"
    q.LOCAL_DIR = q.QA_DIR / "local"
    q.DB_PATH, q.LOCAL_STATUS_MD = q.LOCAL_DIR / "usecases.db", q.LOCAL_DIR / "STATUS.md"
    return root


def test_splitter_skips_page_title_and_code_fences() -> None:
    md = "# Orders\nintro\n## Editing\ntext\n```bash\n# not a heading\n```\n## Adding\ntext\n"
    got = [(s["section_number"], s["section_title"]) for s in q.split_markdown_into_leaf_sections("Orders", "p", 9, md)]
    assert got == [("9.0", "Orders (Overview)"), ("9.1", "Editing"), ("9.2", "Adding")], got


def test_short_title_is_not_a_duplicate_of_a_longer_one() -> None:
    assert q.title_similarity("Search crash", "Search crash after customer rename") < 0.62
    assert q.title_similarity("Chart tooltip clipped near right screen edge", "Chart tooltip clipped at right edge") >= 0.62


def test_doc_block_only_skips_on_matching_heading() -> None:
    page = "# Orders\nYou can export orders to Excel.\n"
    assert q.insert_ai_doc_block(page, "Export", "Ctrl+E exports", None, None, "") is not None
    added = q.insert_ai_doc_block(page, "Export", "Ctrl+E exports", None, None, "")
    assert q.insert_ai_doc_block(added, "Export", "again", None, None, "") is None


def test_local_bug_ids_never_reuse_a_number() -> None:
    root = use_tmp_repo()
    cfg = q.load_config()
    kw = dict(steps=["s"], actual="a", expected="e", severity="3", priority=2, tags=[], marker_tag=None, role=None,
              account=None, uc_id=None, screenshots=[Path("shot.png")], system_info_extra="", iteration_override=None, dry_run=False)
    for t in ("Alpha widget explodes", "Bravo gauge melts", "Charlie table vanishes"):
        q.report_issue(cfg, title=t, **kw)
    (root / "qa/bugs/BUG-0002.md").unlink()
    res = q.report_issue(cfg, title="Delta export freezes", **kw)
    assert res["id"] == "BUG-0004", res
    assert (root / "qa/bugs/BUG-0003.md").read_text().startswith("# Charlie")
    assert "shot.png" in (root / "qa/bugs/BUG-0004.md").read_text()


def test_sql_is_really_read_only() -> None:
    use_tmp_repo()
    conn = q.open_db()
    conn.execute("INSERT INTO test_runs (uc_id, tested_at, result, role, account) VALUES ('x', 't', 'pass', 'r', 'a')")
    conn.commit()
    conn.close()
    try:
        q.cmd_sql(SimpleNamespace(query="WITH x AS (SELECT 1) DELETE FROM test_runs", format="json"))
        raise AssertionError("write was allowed")
    except sqlite3.OperationalError as exc:
        assert "readonly" in str(exc), exc  # not "no such table": a "#" in the path made sqlite open another, empty file
    assert sqlite3.connect(q.DB_PATH).execute("SELECT COUNT(*) FROM test_runs").fetchone()[0] == 1


def test_history_survives_a_use_case_leaving_and_returning() -> None:
    use_tmp_repo()
    uc = {"id": "UC-1", "chapter": "C", "section_title": "S", "role": "r", "title": "T", "steps": ["a"], "expected_result": "e"}
    q.USECASES_DIR.mkdir()
    jsonl = q.USECASES_DIR / "c.jsonl"
    jsonl.write_text(json.dumps(uc) + "\n")
    q.sync_db()
    q.cmd_record_run(SimpleNamespace(uc_id="UC-1", result="fail", tested_at="2026-01-01T00:00:00+00:00", account=None,
                                     duration=None, notes="n", screenshot=None, bug_id=None, doc_updated=None))
    jsonl.write_text("")  # e.g. checked out a branch without it
    q.sync_db()
    jsonl.write_text(json.dumps(uc) + "\n")
    q.sync_db()
    row = sqlite3.connect(q.DB_PATH).execute("SELECT last_tested, last_result, run_count, fail_count FROM use_cases").fetchone()
    assert row == ("2026-01-01T00:00:00+00:00", "fail", 1, 1), row


def test_provision_command_with_braces_and_unsafe_values() -> None:
    use_tmp_repo()
    q.ROLES_FILE.write_text(json.dumps({"default_password": "pw", "roles": [{"id": "op", "test_account": "op1"}]}))
    cmd = 'python -c "import json; print(json.dumps({\'u\': \'{username}\'}))"'
    q.CONFIG_FILE.write_text(json.dumps({"app": {"login": {"provision_command": cmd}}}))
    q.cmd_role_ensure(SimpleNamespace(role="op", account=None))
    try:
        q.cmd_role_ensure(SimpleNamespace(role="op", account="op1; rm -rf ~"))
        raise AssertionError("unsafe username accepted")
    except RuntimeError:
        pass


def test_page_paths_cannot_escape() -> None:
    root = use_tmp_repo()
    assert q.path_inside(root, "docs/a.md") == (root / "docs/a.md").resolve()
    try:
        q.path_inside(root, "../../outside.md")
        raise AssertionError("escaped")
    except RuntimeError:
        pass


def test_manual_commands_only_touch_manual_pages() -> None:
    root = use_tmp_repo()
    (root / "docs").mkdir()
    (root / "docs/guide.md").write_text("# Guide\nhello\n")
    (root / "CLAUDE.md").write_text("rules")
    q.CONFIG_FILE.write_text(json.dumps({"manual": {"local_path": "docs"}}))
    for page in ("CLAUDE.md", "qa/qa_cli.py", "docs/x.py", "docs/../CLAUDE.md"):
        try:
            q.cmd_manual_update(q.build_parser().parse_args(["manual-update", "--page", page, "--title", "T", "--content", "c"]))
            raise AssertionError(f"wrote to {page}")
        except RuntimeError:
            pass
    q.CONFIG_FILE.write_text(json.dumps({"manual": {"local_path": "docs/guide.md"}}))  # the manual may be one file
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        q.cmd_manual_sections(SimpleNamespace(chapter=None))
    page = json.loads(out.getvalue())["sections"][0]["doc_path"]
    q.cmd_manual_update(q.build_parser().parse_args(["manual-update", "--page", page, "--title", "T", "--content", "c"]))
    assert "Added by QA-AI" in (root / "docs/guide.md").read_text(encoding="utf-8")


def test_claude_settings_merge_keeps_user_rules() -> None:
    root = use_tmp_repo()
    settings = root / ".claude/settings.json"
    settings.parent.mkdir()
    settings.write_text(json.dumps({"permissions": {"allow": ["Bash(npm test)", "Edit(qa/**)"], "deny": ["Read(.env)"]}, "model": "x"}))
    q.cmd_install_claude_settings(None)
    q.cmd_install_claude_settings(None)  # idempotent
    data = json.loads(settings.read_text())
    assert data["model"] == "x"
    assert data["permissions"]["allow"] == ["Bash(npm test)", *q.CLAUDE_ALLOW], "the retired Edit(qa/**) must go, the user's rule must stay"
    assert data["permissions"]["deny"] == ["Read(.env)", *q.CLAUDE_DENY]
    assert data["enabledMcpjsonServers"] == ["playwright"]


def test_stack_ensure_waits_instead_of_starting_a_second_stack() -> None:
    srv = socket.socket()
    srv.bind(("127.0.0.1", 0))
    srv.listen()  # accepts connections but never answers HTTP, like a backend still warming up
    port = srv.getsockname()[1]
    use_tmp_repo()
    marker = q.REPO_ROOT / "started"
    q.CONFIG_FILE.write_text(json.dumps({"app": {"healthcheck_urls": [f"http://127.0.0.1:{port}/"], "auto_start_docker": False,
                                                   "start_command": f'python -c "open(r\'{marker}\', \'w\')"'}}))
    try:
        q.cmd_stack_ensure(SimpleNamespace(reset_db=False, timeout=2))
        raise AssertionError("should time out")
    except RuntimeError:
        pass
    finally:
        srv.close()
    assert not marker.exists(), "start_command ran although the stack was already listening"


def test_http_ready_sees_a_vite_dev_server() -> None:
    class Vite(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # Vite only falls back to index.html for HTML requests
            self.send_response(200 if "text/html" in self.headers.get("Accept", "") else 404)
            self.end_headers()

        def log_message(self, *a) -> None:
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), Vite)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    try:
        assert q.http_ready(f"http://127.0.0.1:{srv.server_port}/")
    finally:
        srv.shutdown()


def test_pick_creates_evidence_dir_and_blocked_runs_skip_cooldown() -> None:
    use_tmp_repo()
    q.USECASES_DIR.mkdir()
    uc = {"id": "UC-1", "chapter": "C", "section_title": "S", "role": "r", "title": "T", "steps": ["a"], "expected_result": "e"}
    (q.USECASES_DIR / "c.jsonl").write_text(json.dumps(uc) + "\n")
    args = SimpleNamespace(count=1, days=7, id=None, role=None, chapter=None, section=None, type=None, priority=None,
                           search=None, where=None, seed=1, status=None)

    def pick() -> dict:
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            q.cmd_pick(args)
        return json.loads(buf.getvalue())

    def record(result: str) -> None:
        with contextlib.redirect_stdout(io.StringIO()):
            q.cmd_record_run(SimpleNamespace(uc_id="UC-1", result=result, tested_at=None, account=None, duration=None,
                                             notes="", screenshot=None, bug_id=None, doc_updated=None))

    out = pick()
    assert (q.REPO_ROOT / out["evidence_dir"]).is_dir()
    record("blocked")
    assert pick()["picked_count"] == 1, "a blocked run must not start the cooldown"
    record("pass")
    assert pick()["picked_count"] == 0


def test_local_bug_steps_are_numbered_once() -> None:
    root = use_tmp_repo()
    res = q.report_issue(q.load_config(), title="T", steps=["1. a", "2) b"], actual="x", expected="y", severity="3", priority=2,
                         tags=[], marker_tag=None, role=None, account=None, uc_id=None, screenshots=[], system_info_extra="",
                         iteration_override=None, dry_run=False)
    md = (root / "qa/bugs" / f"{res['id']}.md").read_text(encoding="utf-8")
    assert "1. a\n2. b" in md, md


def test_second_bug_of_a_use_case_is_asked_about_not_hidden_in_a_comment() -> None:
    root = use_tmp_repo()

    def report(title: str, uc: str = "UC-CART-001", **extra) -> tuple[int, dict]:
        (root / "b.json").write_text(json.dumps({"title": title, "steps": ["s"], "actual": f"seen: {title}", "expected": "e", "uc_id": uc, **extra}))
        out, code = io.StringIO(), 0
        with contextlib.redirect_stdout(out):
            try:
                q.cmd_bug_report(q.build_parser().parse_args(["bug-report", "--json-file", str(root / "b.json")]))
            except SystemExit as exc:
                code = exc.code
        return code, json.loads(out.getvalue())

    def logged() -> int:
        conn = q.open_db()
        try:
            return conn.execute("SELECT COUNT(*) FROM local_bugs").fetchone()[0]
        finally:
            conn.close()

    wrong_total, reworded, other = "Total is wrong when a discount is entered", "Discounted orders cost too much", "Operator can approve an order"
    assert report(wrong_total)[1]["id"] == "BUG-0001"
    assert report(wrong_total)[1]["action"] == "commented"  # the same words: no need to ask
    before = (root / "qa/bugs/BUG-0001.md").read_text()
    code, res = report(other)
    assert code == 2 and res["action"] == "undecided" and [b["id"] for b in res["similar_open_bugs"]] == ["BUG-0001"], res
    assert (root / "qa/bugs/BUG-0001.md").read_text() == before and logged() == 2, "something was filed without a decision"
    assert report(other, same_as="new")[1]["id"] == "BUG-0002"
    assert other not in (root / "qa/bugs/BUG-0001.md").read_text()
    assert [b["id"] for b in report(reworded)[1]["similar_open_bugs"]] == ["BUG-0001", "BUG-0002"]
    assert report(reworded, same_as="BUG-0001")[1] == {"action": "commented", "provider": "local", "id": "BUG-0001", "url": str(root / "qa/bugs/BUG-0001.md")}
    assert f"seen: {reworded}" in (root / "qa/bugs/BUG-0001.md").read_text()
    # one bug met in two use cases, titles from a benchmark run: ask, and only about the similar one
    export, no_match = "Export CSV ignores the current filters and sorting and always exports all orders", "Export CSV with a filter that matches nothing returns all orders instead of an empty file"
    assert report(export, uc="UC-CART-004")[1]["id"] == "BUG-0003"  # nothing similar and no other bug of this use case: no need to ask
    code, res = report(no_match, uc="UC-CART-039")
    assert code == 2 and [b["id"] for b in res["similar_open_bugs"]] == ["BUG-0003"], res
    assert report(no_match, uc="UC-CART-039", same_as="BUG-0003")[1]["action"] == "commented"
    try:
        report(reworded, same_as="BUG-0099")
        raise AssertionError("commented on a bug that does not exist")
    except RuntimeError:
        pass


def test_open_bugs_are_read_the_same_way_from_github_and_azure() -> None:
    use_tmp_repo()
    want = [{"id": "7", "title": "Old bug", "tags": ["qa-ai", "uc:uc-cart-001"]}]
    real_run, real_ado = subprocess.run, q.ado_request
    gh = [{"number": 7, "title": "Old bug", "url": "u", "labels": [{"name": "qa-ai"}, {"name": "uc:UC-CART-001"}]}]
    q.subprocess.run = lambda cmd, **kw: SimpleNamespace(returncode=0, stdout=json.dumps(gh)) if cmd[:3] == ["gh", "issue", "list"] else real_run(cmd, **kw)
    q.ado_request = lambda cfg, path, **kw: ({"workItems": [{"id": 7}]} if "wiql" in path else
                                             {"value": [{"id": 7, "fields": {"System.Title": "Old bug", "System.Tags": "qa-ai; uc:UC-CART-001"}}]})
    try:
        for tracker in ({"provider": "github"}, {"provider": "azure-devops", "azure_org": "https://dev.azure.com/o/", "azure_project": "p"}):
            q.CONFIG_FILE.write_text(json.dumps({"tracker": tracker}))
            cfg = q.load_config()
            assert [{k: i[k] for k in ("id", "title", "tags")} for i in q.open_qa_issues(cfg, "qa-ai")] == want, tracker
            kw = dict(title="Another defect", steps=["s"], actual="a", expected="e", severity="3 - Medium", priority=2, tags=[], marker_tag="uc:UC-CART-001",
                      role=None, account=None, uc_id="UC-CART-001", screenshots=[], system_info_extra="", iteration_override="1", dry_run=True)
            assert [q.report_issue(cfg, **kw, same_as=s)["action"] for s in (None, "new", "#7")] == ["undecided", "would_create", "would_comment"], tracker
    finally:
        q.subprocess.run, q.ado_request = real_run, real_ado


def test_git_bash_rewritten_wiki_page_is_restored() -> None:
    if not shutil.which("cygpath"):
        return  # only Git Bash on Windows rewrites paths
    root = subprocess.run(["cygpath", "-m", "/"], capture_output=True, text=True).stdout.strip().rstrip("/")
    old = os.environ.get("MSYSTEM")
    os.environ["MSYSTEM"] = "MINGW64"
    try:
        assert q.page_arg(root + "/User Manual/Orders") == "/User Manual/Orders"
        assert q.page_arg("User Manual/Orders") == "User Manual/Orders"
        assert q.page_arg("D:/elsewhere/page.md") == "D:/elsewhere/page.md"
    finally:
        if old is None:
            os.environ.pop("MSYSTEM")
        else:
            os.environ["MSYSTEM"] = old


def test_bug_report_uses_severity_and_priority_from_the_json_file() -> None:
    root = use_tmp_repo()
    for sev, prio, want in (("1 - Critical", 1, ("1 - Critical", 1)), ("high", "P1", ("2 - High", 1)), (None, None, ("3 - Medium", 2))):
        bug = {"title": f"Bug {sev}", "steps": ["s"], "actual": "a", "expected": "e", "severity": sev, "priority": prio, "same_as": "new"}
        (root / "bug.json").write_text(json.dumps({k: v for k, v in bug.items() if v is not None}))
        q.cmd_bug_report(q.build_parser().parse_args(["bug-report", "--json-file", str(root / "bug.json")]))
        assert sqlite3.connect(q.DB_PATH).execute("SELECT severity, priority FROM local_bugs ORDER BY id DESC").fetchone() == want


def test_bug_report_leaves_out_the_phones_serial_number() -> None:
    use_tmp_repo()
    cfg = q.load_config()
    cfg["tracker"].update(provider="github", github_repo="o/r")
    cfg["android"]["serial"] = "FAKE123"
    sent = []

    def fake_run(cmd, **_kw):
        sent.append(cmd)
        return subprocess.CompletedProcess(cmd, 0, "https://github.com/o/r/issues/1\n", "")

    with mock.patch.object(q, "open_qa_issues", return_value=[]), mock.patch.object(q.subprocess, "run", fake_run):
        q.report_issue(cfg, title="Tabs hidden on FAKE123", steps=["Take FAKE123", "Open the app"], actual="Hidden (FAKE123)", expected="Shown",
                       severity="3 - Medium", priority=2, tags=[], marker_tag=None, role=None, account=None, uc_id=None, screenshots=[],
                       system_info_extra="Phone FAKE123, 1080x2316", iteration_override=None, dry_run=False)
    issue = next(c for c in sent if c[:3] == ["gh", "issue", "create"])
    assert "FAKE123" not in str(sent), sent
    assert "1080x2316" in str(issue) and "2. Open the app" in str(issue), issue


def test_each_vulnerability_gets_its_own_issue() -> None:
    root = use_tmp_repo()
    path = "src/backend/Application/Controllers/BillingController.cs"
    sqli = {"title": "SQL injection in order search", "category": "injection", "file": path}

    def publish(*findings: dict) -> list:
        (root / "f.json").write_text(json.dumps({"findings": findings}))
        q.cmd_vuln_report(q.build_parser().parse_args(["vuln-report", "--findings-file", str(root / "f.json")]))
        rows = sqlite3.connect(q.DB_PATH).execute("SELECT tracker_action FROM local_vulnerabilities ORDER BY id").fetchall()
        return [r[0] for r in rows][-len(findings):]

    same_file = {"title": "Missing authorization in order search", "category": "authorization", "file": path}
    other_file = {**sqli, "file": path.replace("Billing", "Orders")}
    assert publish(sqli, same_file, other_file) == ["created"] * 3
    reworded = {**sqli, "title": "SQL injection in the order search field"}
    assert publish(sqli, reworded) == ["commented"] * 2


def test_audit_init_copies_the_skill() -> None:
    root = use_tmp_repo()
    (root / ".claude/skills/security-audit").mkdir(parents=True)
    (root / ".claude/skills/security-audit/advise.cjs").write_text("x")
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        q.cmd_audit_init(None)
    assert (root / json.loads(out.getvalue())["out"] / "skill/advise.cjs").is_file()


def test_unclear_findings_and_public_repos_are_not_published() -> None:
    root = use_tmp_repo()
    confirmed = {"title": "SQL injection", "file": "a.py", "check": {"verdict": "confirmed"}}
    unclear = {"title": "Maybe open redirect", "file": "b.py", "check": {"verdict": "unclear"}}
    (root / "f.json").write_text(json.dumps({"findings": [confirmed, unclear]}))
    args = q.build_parser().parse_args(["vuln-report", "--findings-file", str(root / "f.json")])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        q.cmd_vuln_report(args)
    res = json.loads(out.getvalue())
    assert [r["title"] for r in res["results"]] == ["SQL injection"]
    assert [r["title"] for r in res["unclear_not_published"]] == ["Maybe open redirect"]

    real_visibility, real_report = q.github_visibility, q.report_issue
    filed: list[str] = []
    q.report_issue = lambda cfg, **kw: filed.append(kw["title"]) or {"action": "created", "id": "1"}
    try:
        for visibility, allow, want in (("PUBLIC", False, 0), ("", False, 0), ("PRIVATE", False, 1), ("PUBLIC", True, 1)):
            filed.clear()
            q.github_visibility = lambda cfg: visibility
            q.CONFIG_FILE.write_text(json.dumps({"tracker": {"provider": "github"}, "security_audit": {"allow_public_issues": allow}}))
            try:
                q.cmd_vuln_report(args)
            except RuntimeError:
                pass
            assert len(filed) == want, (visibility, allow, filed)
    finally:
        q.github_visibility, q.report_issue = real_visibility, real_report


def test_upsert_loses_no_use_case() -> None:
    root = use_tmp_repo()

    def upsert(*cases: tuple) -> None:
        (root / "b.json").write_text(json.dumps([{"id": i, "chapter": c, "title": t, "section_title": "S", "role": "r", "steps": ["a"],
                                                  "expected_result": "e"} for i, c, t in cases]))
        q.cmd_upsert_uc(SimpleNamespace(file=str(root / "b.json")))

    upsert(("UC-1", "Q&A", "one"), ("UC-2", "Q / A", "two"), ("UC-3", "注文", "three"), ("UC-4", "顧客", "four"))  # only two slugs
    assert len(q.load_all_jsonl()) == 4
    page = (q.USECASES_MD_DIR / "q-a.md").read_text(encoding="utf-8")
    assert "`UC-1`" in page and "`UC-2`" in page
    upsert(("UC-5", "Zebra", "old"))
    (q.USECASES_MD_DIR / "mine.md").write_text("# My notes\n")
    upsert(("UC-5", "Apple", "new"))  # moved: the copy left in zebra.jsonl was read last and won
    assert {r["id"]: r["title"] for r in q.load_all_jsonl()}["UC-5"] == "new"
    assert sorted(p.name for p in q.USECASES_MD_DIR.iterdir()) == ["INDEX.md", "apple.md", "mine.md", "q-a.md", "section.md"]


def test_json_files_may_have_a_bom() -> None:
    use_tmp_repo()
    q.CONFIG_FILE.write_text(json.dumps({"project_name": "X"}), encoding="utf-8-sig")
    assert q.load_config()["project_name"] == "X"


def test_playwright_server_is_added_to_an_existing_mcp_json() -> None:
    root = use_tmp_repo()
    mcp = root / ".mcp.json"
    mcp.write_text(json.dumps({"mcpServers": {"github": {"command": "x"}}}))
    q.cmd_install_claude_settings(None)
    servers = json.loads(mcp.read_text())["mcpServers"]
    template = json.loads((Path(q.__file__).parents[1] / "mcp.json").read_text())["mcpServers"]
    assert servers == {"github": {"command": "x"}, **template}
    own = {"mcpServers": {"playwright": {"command": "mine"}}}
    mcp.write_text(json.dumps(own))
    q.cmd_install_claude_settings(None)
    assert json.loads(mcp.read_text()) == own


def test_stack_ensure_with_a_start_command_that_keeps_running() -> None:
    root = use_tmp_repo()
    (root / "dev.py").write_text(
        "import http.server, os, sys, threading\n"
        "threading.Timer(15, os._exit, [0]).start()\n"  # so the test leaves nothing behind
        "http.server.HTTPServer(('127.0.0.1', int(sys.argv[1])), http.server.SimpleHTTPRequestHandler).serve_forever()\n")

    def free_port() -> int:
        with socket.socket() as s:
            s.bind(("127.0.0.1", 0))
            return s.getsockname()[1]

    def ensure(cmd: str, url_port: int, timeout: int, reset: bool = False) -> str:
        q.CONFIG_FILE.write_text(json.dumps({"app": {"healthcheck_urls": [f"http://127.0.0.1:{url_port}/"], "auto_start_docker": False,
                                                     "start_command": cmd, "reset_command": cmd}}))
        try:
            q.cmd_stack_ensure(SimpleNamespace(reset_db=reset, timeout=timeout))
            return ""
        except RuntimeError as exc:
            return str(exc)

    port, dead_port = free_port(), free_port()
    assert ensure(f"python dev.py {port}", port, 10) == ""  # like `npm run dev`
    start = time.time()
    assert ensure('python -c "import time; time.sleep(3)"', port, 10, reset=True) == ""
    assert time.time() - start >= 3, "the old stack's answer was taken for the reset one"
    start = time.time()
    assert "is still running" in ensure(f"python dev.py {free_port()}", dead_port, 2)
    assert time.time() - start < 12
    failed = ensure("python -c \"print('no such service'); raise SystemExit(3)\"", dead_port, 10)
    assert "exit 3" in failed and "no such service" in failed, failed


def test_launchers_pass_one_intact_prompt() -> None:
    """run.sh and run.ps1 with a stub `claude`: the prompt stays one argument and starts with the slash command."""
    root = use_tmp_repo()
    shutil.copytree(Path(q.__file__).parent, root / "qa", dirs_exist_ok=True)
    srv = http.server.HTTPServer(("127.0.0.1", 0), http.server.SimpleHTTPRequestHandler)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    q.CONFIG_FILE.write_text(json.dumps({"app": {"healthcheck_urls": [f"http://127.0.0.1:{srv.server_port}/"]}}))
    stub = root / "stub"
    stub.mkdir()
    (stub / "argv.py").write_text("import json, sys\nprint('ARGV' + json.dumps(sys.argv[1:]))\n")
    (stub / "claude").write_bytes(b'#!/bin/sh\nexec python "$(dirname "$0")/argv.py" "$@"\n')
    (stub / "claude").chmod(0o755)
    (stub / "claude.ps1").write_text('& python "$PSScriptRoot\\argv.py" @args\n')
    env = {**os.environ, "PATH": f"{stub}{os.pathsep}{os.environ['PATH']}"}

    def prompt(*cmd: str) -> str:
        res = subprocess.run(cmd, capture_output=True, env=env, cwd=root, text=True, encoding="utf-8", errors="replace")
        line = next((ln for ln in res.stdout.splitlines() if ln.startswith("ARGV")), None)
        assert line, res.stdout + res.stderr
        argv = json.loads(line[4:])
        assert argv[0] == "-p" and argv[2] == "--allowedTools", argv
        return argv[1]

    bash = "bash"
    if sys.platform == "win32":  # plain "bash" may be WSL
        git_core = subprocess.run(["git", "--exec-path"], capture_output=True, text=True).stdout.strip()
        bash = str(Path(git_core).parents[2] / "bin/bash.exe")
    assert prompt(bash, "qa/run.sh", "generate", "--chapter", "Order Management", "--per-section", "6") == "/qa-generate --chapter 'Order Management' --per-section 6"
    assert prompt(bash, "qa/run.sh", "test") == "/qa-test"
    if sys.platform == "win32":
        ps = ("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", "qa\\run.ps1")
        assert prompt(*ps, "generate", "-Chapter", "Order Management") == "/qa-generate --chapter 'Order Management' --per-section 6"
        assert prompt(*ps, "test") == "/qa-test"  # the counts come from the config unless given
        assert prompt(*ps, "test", "-Count", "3", "-Search", "a b") == "/qa-test --count 3 --search 'a b'"
    srv.shutdown()


def test_piped_output_is_utf8() -> None:
    root = use_tmp_repo()
    shutil.copy(q.__file__, root / "qa/qa_cli.py")
    (root / "docs/manual").mkdir(parents=True)
    (root / "docs/manual/a.md").write_text("# Zamówienia\nkrok 1 → krok 2 ✅\n", encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k not in ("PYTHONUTF8", "PYTHONIOENCODING")}
    res = subprocess.run([sys.executable, str(root / "qa/qa_cli.py"), "manual-read", "--page", "docs/manual/a.md"], capture_output=True, env=env)
    assert "krok 1 → krok 2 ✅" in res.stdout.decode("utf-8"), res.stderr


def test_save_test_renders_quoted_steps_and_keeps_only_passing_tests() -> None:
    root = use_tmp_repo()
    q.USECASES_DIR.mkdir()
    uc = {"id": "UC-RES-004", "chapter": "C", "section_title": "S", "role": "pm", "title": "All resources", "steps": ["a"],
          "expected_result": "e"}
    (q.USECASES_DIR / "c.jsonl").write_text(json.dumps(uc) + "\n")
    spec_file = root / "qa" / "steps.json"
    spec = {"uc_id": "UC-RES-004", "account": "production_manager", "start_path": "resources", "steps": [
        {"do": "click", "target": {"testid": "batch-button-Columns"}},
        {"do": "fill", "target": {"placeholder": "Search"}, "value": "x'); require('child_process').exec('calc'); ('"},
        {"do": "expect_visible", "target": {"role": "cell", "name": "Tanker", "exact": True}},
        {"do": "expect_url", "value": "/resources?x=1"},
        {"do": "expect_text", "target": {"testid": "top-menu", "nth": -1}, "value": "Resources"},
    ]}
    spec_file.write_text(json.dumps(spec))
    exit_code = {"v": 0}
    q.CONFIG_FILE.write_text(json.dumps({"testing": {"generated_tests": {
        "dir": "tests/qa-ai", "run_cwd": ".", "run_command": "python -c \"import sys; sys.exit(int(open('rc').read()))\"",
        "imports": ["import { test, expect } from '@playwright/test';", "import { login } from '../e2e/utils';"],
        "login": "await login(page, {path}, {username});"}}}))

    def save() -> dict:
        (root / "rc").write_text(str(exit_code["v"]))
        buf = io.StringIO()
        with contextlib.redirect_stdout(buf):
            q.cmd_save_test(SimpleNamespace(json_file=str(spec_file)))
        return json.loads(buf.getvalue())

    try:
        save()
        raise AssertionError("must refuse a use case without a passing run")
    except RuntimeError:
        pass
    with contextlib.redirect_stdout(io.StringIO()):
        q.cmd_record_run(SimpleNamespace(uc_id="UC-RES-004", result="pass", tested_at=None, account=None, duration=None,
                                         notes="", screenshot=None, bug_id=None, doc_updated=None))
    assert save()["status"] == "saved"
    src = (root / "tests/qa-ai/uc-res-004.spec.js").read_text(encoding="utf-8")
    assert 'await login(page, "resources", "production_manager");' in src
    assert 'page.getByTestId("batch-button-Columns").click();' in src
    assert 'page.getByRole("cell", {"name": "Tanker", "exact": true})' in src
    assert '.fill("x\'); require(\'child_process\').exec(\'calc\'); (\'")' in src, "values stay inside one JS string"
    assert "toHaveURL(new RegExp(" in src
    assert 'page.getByTestId("top-menu").last()).toContainText("Resources")' in src

    exit_code["v"] = 1  # a later failing draft must not replace the saved test
    spec["steps"][0]["target"]["testid"] = "renamed"
    spec_file.write_text(json.dumps(spec))
    res = save()
    assert res["status"] == "failed" and not (q.LOCAL_DIR / "rejected-tests").exists()
    assert (root / "tests/qa-ai/uc-res-004.spec.js").read_text(encoding="utf-8") == src

    for bad in ({"do": "eval", "value": "x"}, {"do": "click", "target": {"css": "#x"}}, {"do": "click", "target": {"role": "a)b"}}):
        try:
            q.render_step(bad)
            raise AssertionError(f"accepted {bad}")
        except RuntimeError:
            pass


def test_old_database_is_migrated_and_delete_keeps_history() -> None:
    root = use_tmp_repo()
    q.LOCAL_DIR.mkdir()
    old = sqlite3.connect(q.DB_PATH)  # a use_cases table from before doc_path and priority existed
    old.execute("CREATE TABLE use_cases (id TEXT PRIMARY KEY, chapter TEXT NOT NULL, section_title TEXT NOT NULL, role TEXT NOT NULL, title TEXT NOT NULL)")
    old.execute("CREATE TABLE test_runs (run_id INTEGER PRIMARY KEY AUTOINCREMENT, uc_id TEXT NOT NULL, tested_at TEXT NOT NULL, result TEXT NOT NULL)")
    old.execute("INSERT INTO test_runs (uc_id, tested_at, result) VALUES ('UC-OLD', '2026-01-01T00:00:00+00:00', 'fail')")
    old.commit()
    old.close()
    batch = [{"id": i, "chapter": c, "title": "t", "section_title": "S", "role": "r", "steps": ["a"], "expected_result": "e"}
             for i, c in (("UC-OLD", "Login"), ("UC-NEW", "login"), ("UC-X", "Orders"))]
    (root / "b.json").write_text(json.dumps(batch))
    q.cmd_upsert_uc(SimpleNamespace(file=str(root / "b.json")))
    assert len(q.load_all_jsonl()) == 3
    q.cmd_delete_uc(SimpleNamespace(id=None, chapter="LOGIN"))  # both spellings share login.jsonl
    assert [r["id"] for r in q.load_all_jsonl()] == ["UC-X"]
    assert sqlite3.connect(q.DB_PATH).execute("SELECT COUNT(*) FROM test_runs").fetchone()[0] == 1


def test_mail_only_goes_to_reserved_domains() -> None:
    root = use_tmp_repo()
    for addr, code in (("a@example.com", 0), ("b@mail.test", 0), ("c@company.com", 3), ("d@example.com.evil.io", 3)):
        try:
            q.cmd_mail_check(SimpleNamespace(address=addr))
        except SystemExit as e:
            assert e.code == code, (addr, e.code)
    (root / "qa/qa.config.json").write_text(json.dumps({"testing": {"mail_catcher": True}}))
    try:
        q.cmd_mail_check(SimpleNamespace(address="c@company.com"))
    except SystemExit as e:
        assert e.code == 0


def test_mail_check_explains_text_without_an_at_sign_but_never_calls_it_safe() -> None:
    use_tmp_repo()
    for text in ("nie-email", "test", "localhost", "mail.example.com", ""):  # a user name can look like a safe domain
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            try:
                q.cmd_mail_check(SimpleNamespace(address=text))
            except SystemExit as e:
                assert e.code == 3, (text, e.code)
        res = json.loads(out.getvalue())
        assert res["send_allowed"] is False and "user name" in res["note"], res
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            q.cmd_mail_check(SimpleNamespace(address="c@company.com"))
        except SystemExit as e:
            assert e.code == 3
    assert "note" not in json.loads(out.getvalue())


def test_chapter_name_comes_from_the_page_title() -> None:
    assert q.page_chapter_name("orders", "```\n# not a title\n```\n# Order Management\n## Add\n") == "Order Management"
    assert q.page_chapter_name("user-settings", "## Profile\ntext\n") == "User settings"


def test_cli_errors_are_one_line_not_a_traceback() -> None:
    root = use_tmp_repo()
    shutil.copy(Path(q.__file__), root / "qa/qa_cli.py")
    r = subprocess.run([sys.executable, str(root / "qa/qa_cli.py"), "sql", "SELECT * FROM no_such_table"], capture_output=True, text=True)
    assert r.returncode == 1 and r.stderr.startswith("error:") and "Traceback" not in r.stderr, r.stderr


PKG = "com.example.app"
APP = (PKG, f"{PKG}/{PKG}.MainActivity")  # (package, title) of a window


def node(bounds: str, *children, cls: str = "TextView", id: str = "", desc: str = "", **attrs: str):
    """One element of a UIAutomator dump."""
    n = q.ET.Element("node", {"text": "", "resource-id": id, "class": f"android.widget.{cls}", "package": PKG, "content-desc": desc, "bounds": bounds, **attrs})
    n.extend(children)
    return n


class FakePhone:
    """Answers qa_cli's `adb` calls like one phone. `focus` and `screens` hold one entry per look at them; the last one stays."""

    def __init__(self) -> None:
        self.focus = [[APP]]  # the focused window of each display
        self.screens = [node("[0,0][1080,2340]", node("[40,100][1040,200]", text="Welcome"), cls="FrameLayout")]
        self.icons, self.image = f"{PKG}/.MainActivity", b"\x89PNG\r\n\x1a\n..."
        self.keyboard, self.touch = False, "touchable region=SkRegion((0,1289,1080,2340))"  # is it open, and what its window says
        self.says, self.exit_code = "", 0  # the answer to `input` and `am`
        self.done: list[str] = []  # everything that acts on the phone
        self.clock = 0.0

    def sleep(self, sec: float) -> None:
        self.clock += sec

    def run(self, cmd: list, **_kw) -> SimpleNamespace:
        assert cmd[:3] == ["adb", "-s", "FAKE123"], f"not for the configured device: {cmd}"
        return SimpleNamespace(returncode=self.exit_code, stdout=self.answer(*cmd[3:]))

    def answer(self, mode: str, command: str) -> bytes:
        def look(states: list):
            return states.pop(0) if len(states) > 1 else states[0]

        if (mode, command) == ("exec-out", "screencap -p"):
            return self.image
        if (mode, command) == ("exec-out", "uiautomator dump /dev/tty"):
            screen = look(self.screens)
            if screen is None:
                return b"ERROR: could not get idle state.\n"
            xml = q.ET.tostring(screen, encoding="unicode")
            return f"<?xml version='1.0' encoding='UTF-8' standalone='yes' ?><hierarchy rotation=\"0\">{xml}</hierarchy>UI hierchary dumped to: /dev/tty\n".encode()
        assert mode == "shell", (mode, command)
        if command in ("dumpsys window displays; dumpsys window windows", "dumpsys window windows"):
            wins = look(self.focus) if "displays" in command else self.focus[0]
            focus = [f"  mCurrentFocus=Window{{f0c{i} u0 {title}}}" for i, (_, title) in enumerate(wins)] or ["  mCurrentFocus=null"]
            every = [("ba5", "com.android.systemui", "NavigationBar0"), ("1e3", "com.example.keyboard", "InputMethod"), *((f"f0c{i}", *w) for i, w in enumerate(wins))]
            blocks = [f"  Window #{i} Window{{{win} u0 {title}}}:\n    mDisplayId=0 mSession=Session{{1 2:u0a3}}\n    mOwnerUid=10050 showForAllUsers=false package={owner} appop=NONE\n"
                      f"    {self.touch if title == 'InputMethod' else 'touchable region=SkRegion((0,0,1080,2340))'}\n    mFrame=[0,0][1080,2340]" for i, (win, owner, title) in enumerate(every)]
            return "\n".join([*(["WINDOW MANAGER DISPLAY CONTENTS (dumpsys window displays)", *focus] if "displays" in command else []), "WINDOW MANAGER WINDOWS (dumpsys window windows)", *blocks]).encode()
        if command == "dumpsys input_method":
            return f"  mShowRequested=true mInputShown={str(self.keyboard).lower()}\n".encode()
        if command == f"cmd package query-activities --brief {PKG}":
            return (f"1 activities found:\n  Activity #0:\n    priority=0 match=0x108000 isDefault=true\n    {self.icons}\n" if self.icons else "No activities found\n").encode()
        assert command.startswith(("input ", "am start ")), command
        self.done.append(command)
        return self.says.encode()


@contextlib.contextmanager
def fake_phone():
    use_tmp_repo()
    q.CONFIG_FILE.write_text(json.dumps({"android": {"serial": "FAKE123", "package": PKG}}))
    phone = FakePhone()
    with (mock.patch.object(q.subprocess, "run", phone.run), mock.patch.object(q.shutil, "which", lambda name: name),
          mock.patch.object(q, "time", SimpleNamespace(time=lambda: phone.clock, sleep=phone.sleep))):
        yield phone


def android(*argv: str) -> str:
    """What `qa_cli.py android-<argv>` prints, "error: ..." included."""
    args = q.build_parser().parse_args([f"android-{argv[0]}", *argv[1:]])
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        try:
            q.COMMANDS[args.cmd](args)
        except (RuntimeError, OSError) as exc:
            print(f"error: {exc}")
    return out.getvalue().strip()


def test_android_commands_refuse_when_the_app_is_not_in_front_or_nothing_is_configured() -> None:
    every = (["snapshot"], ["tap", "--text", "Welcome"], ["type", "--text", "x"], ["swipe", "1", "2", "3", "4"], ["key", "BACK"], ["screenshot", "--filename", "r/a.png"])
    with fake_phone() as phone:
        (q.LOCAL_DIR / "runs/r").mkdir(parents=True)
        for wins, named in (([("com.google.android.permissioncontroller", "x/GrantPermissionsActivity")], "GrantPermissionsActivity (com.google.android.permissioncontroller)"),
                            ([("com.android.systemui", "NotificationShade")], "NotificationShade"),  # locked, or the shade is open
                            ([("com.android.chrome", f"{PKG}/{PKG}.MainActivity")], "(com.android.chrome)"),  # the owner counts, not the title
                            ([APP, ("com.android.chrome", "on a second display")], "on a second display"),
                            ([], "is the screen off?")):
            phone.focus = [wins]
            for argv in every:
                out = android(*argv)
                assert out.startswith(f"error: {PKG} is not in front") and named in out, (argv, out)
        phone.focus = [[APP]]
        for cfg in ({}, {"serial": "FAKE123"}, {"package": PKG}):
            q.CONFIG_FILE.write_text(json.dumps({"android": cfg}))
            for argv in (*every, ["launch"]):
                assert "Set android.serial" in android(*argv), (cfg, argv)
        assert phone.done == [] and not list((q.LOCAL_DIR / "runs/r").iterdir())
        for key in ("POWER", "WAKEUP", "MENU"):  # they can unlock a phone
            try:
                with contextlib.redirect_stderr(io.StringIO()):
                    android("key", key)
                raise AssertionError(f"pressed {key}")
            except SystemExit:
                pass


def test_android_commands_work_in_a_menu_of_the_app_and_right_after_a_screen_change() -> None:
    with fake_phone() as phone:
        phone.focus = [[(PKG, "PopupWindow:1f2e")]]
        assert "Welcome" in android("snapshot")
        phone.focus = [[], [], [APP]]
        assert android("key", "BACK") == "" and android("swipe", "540", "1800", "540", "700", "--ms", "400") == ""
        assert phone.done == ["input keyevent KEYCODE_BACK", "input swipe 540 1800 540 700 400"]
        phone.exit_code, phone.says = 1, "adb: device 'FAKE123' not found"
        with mock.patch.object(phone, "answer", lambda *_: phone.says.encode()):
            assert android("snapshot") == "error: adb: device 'FAKE123' not found"
        with mock.patch.object(q.shutil, "which", lambda name: None):
            assert "adb is not on PATH" in android("snapshot")


def profile_screen():
    return node("[0,0][1080,2340]",
                node("[40,200][1040,300]", text="Save your\u00a0profile\nand photos"),
                node("[900,60][1040,200]", node("[930,90][1010,170]", cls="ImageView"), cls="ImageButton", clickable="true"),  # an icon without a name
                node("[40,400][1040,520]", cls="EditText", id=f"{PKG}:id/name", text="Zoë", clickable="true", focused="true"),
                node("[40,600][1040,700]", node("[60,610][400,690]", text="Save"), cls="Button", desc="Save", clickable="true", enabled="false"),
                node("[40,800][1040,900]", cls="Switch", id="push", checkable="true", checked="false"),
                node("[40,1000][500,1100]", text="Delete"), node("[600,1000][1040,1100]", text="Delete"),
                node("[0,0][0,0]", text="Imprint"), node("[40,2300][1040,2250]", text="Sign out"),  # scrolled out of view
                node("[0,0][99,99]", text="12:30", package="com.android.systemui"), cls="FrameLayout")


def test_android_snapshot_lists_texts_ids_positions_and_states() -> None:
    with fake_phone() as phone:
        phone.screens, phone.keyboard = [None, profile_screen()], True  # the first dump fails while something moves
        *lines, keyboard = android("snapshot").splitlines()
        assert lines == ["[0,0][1080,2340] FrameLayout", '[40,200][1040,300] TextView "Save your profile and photos"', "[900,60][1040,200] ImageButton clickable",
                         '[40,400][1040,520] EditText "Zoë" #name clickable focused', '[40,600][1040,700] Button "Save" clickable disabled', '[60,610][400,690] TextView "Save"',
                         "[40,800][1040,900] Switch #push unchecked", '[40,1000][500,1100] TextView "Delete"', '[600,1000][1040,1100] TextView "Delete"'], lines
        assert keyboard == "The keyboard is open and covers [0,1289][1080,2340]. `android-key BACK` closes it."
        phone.screens = [None]
        assert android("snapshot") == "error: The app's screen cannot be read: ERROR: could not get idle state."
        phone.screens = [node("[0,0][1080,2340]", text="a private chat", package="com.example.chat")]  # came to the front just now
        assert "private" not in android("snapshot")


def test_android_tap_hits_the_middle_of_one_element_or_nothing() -> None:
    with fake_phone() as phone:
        phone.screens = [profile_screen()]
        for argv, where in ((["--text", "Save"], "230 650"),  # not the heading that contains it; the button and the text inside it are one element
                            (["--text", "PROFILE and"], "540 250"), (["--id", "name"], "540 460"), (["--id", f"{PKG}:id/name"], "540 460"), (["--text", "Delete", "--nth", "1"], "820 1050")):
            assert android("tap", *argv).startswith("tapped ["), argv
            assert phone.done.pop() == f"input tap {where}", argv
        for argv, matches in ((["--text", "Delete"], 2), (["--text", "Delete", "--nth", "2"], 2), (["--text", "Delete", "--nth", "-1"], 2), (["--text", "Imprint"], 0), (["--id", "sav"], 0)):
            out = android("tap", *argv)
            assert out.startswith(f"error: Nothing was tapped: {matches} elements match") and len(out.splitlines()) == 1 + matches, out
        assert phone.done == []


def test_android_taps_and_swipes_never_begin_on_the_open_keyboard() -> None:
    city, send = ["tap", "--id", "city"], ["tap", "--text", "Send"]
    with fake_phone() as phone:
        phone.screens = [node("[0,0][1080,2340]", node("[900,1158][1040,1267]", cls="Button", text="Send"), node("[63,2000][1017,2150]", cls="EditText", id="city"), cls="FrameLayout")]
        phone.keyboard = True
        for argv, at in ((city, "540,2075"), (["swipe", "540", "1289", "540", "900"], "540,1289")):
            assert android(*argv) == f"error: Nothing was sent: {at} is on the keyboard. The keyboard is open and covers [0,1289][1080,2340]. `android-key BACK` closes it."
        assert phone.done == []
        android(*send), android("swipe", "540", "1288", "540", "2000")  # right above it
        assert phone.done == ["input tap 970 1212", "input swipe 540 1288 540 2000 300"]

        phone.done.clear()
        phone.touch = "mTouchableInsets=0"  # it does not say where it is
        for argv in (city, send):
            assert "may be on the keyboard" in android(*argv)
        assert "does not say where" in android("snapshot") and phone.done == []

        phone.touch = "touchable region=SkRegion((90,1100,990,1700)(0,2200,1080,2340))"  # floating, with a bar at the bottom
        assert "970,1212 is on the keyboard" in android(*send) and "540,2250 is on the keyboard" in android("swipe", "540", "2250", "540", "900")
        assert android(*city).startswith("tapped")
        phone.touch = "touchable region=SkRegion()"  # a hardware keyboard: nothing is covered
        assert android(*city).startswith("tapped") and "eyboard" not in android("snapshot")
        phone.keyboard, phone.touch = False, "touchable region=SkRegion((0,1289,1080,2340))"  # closed, but its window still exists
        assert android(*city).startswith("tapped") and "eyboard" not in android("snapshot")


def test_android_snapshot_marks_a_text_that_may_be_only_the_example_in_an_empty_field() -> None:
    with fake_phone() as phone:
        phone.screens = [node("[0,0][1080,2340]", node("[40,100][1040,200]", cls="EditText", text="London", desc="City", hint="London"),
                              node("[40,300][1040,400]", cls="EditText", text="Jane", desc="Name", hint="Your name"),
                              node("[40,500][1040,600]", cls="EditText", text="Berlin", desc="Work"),  # no hint in the dump, before Android 16
                              node("[40,700][1040,800]", cls="ImageButton", desc="Menu", hint=""), cls="FrameLayout")]
        assert android("snapshot").splitlines()[1:] == ['[40,100][1040,200] EditText "London" (maybe only example text) "City"', '[40,300][1040,400] EditText "Jane" "Name"',
                                                        '[40,500][1040,600] EditText "Berlin" "Work"', '[40,700][1040,800] ImageButton "Menu"']
        assert android("tap", "--text", "London").startswith("tapped [40,100][1040,200]")


def test_android_type_reaches_the_field_unchanged_or_not_at_all() -> None:
    with fake_phone() as phone:
        for text in ("Jane Doe", "it's \"50%\" & <b>$HOME</b>; `ls` \\ | *", "100%safe %s%%s", "-5"):
            phone.done.clear()
            assert android("type", "--text", text) == ""
            args = [shlex.split(c) for c in phone.done]  # as the phone's shell does
            assert all(len(a) == 3 and a[:2] == ["input", "text"] for a in args), args
            assert "".join(a[2].replace("%s", " ") for a in args) == text, args  # `input text` turns %s into a space
        phone.done.clear()
        for text in ("Zoë", "two\nlines", ""):
            assert "Nothing was typed" in android("type", "--clear", "--text", text)
        assert phone.done == []
        android("type", "--clear", "--text", "new")
        assert phone.done == ["input keycombination KEYCODE_CTRL_LEFT KEYCODE_A", "input keyevent KEYCODE_DEL", "input text new"]
        phone.says = "Usage: input ...\n\nError: Unknown command: keycombination\n"  # before Android 12, with exit code 0
        assert android("type", "--clear", "--text", "new") == "error: Error: Unknown command: keycombination"


def test_android_launch_waits_for_the_first_screen_or_says_why_there_is_none() -> None:
    home, blank = [("com.example.launcher", "com.example.launcher/.Home")], node("[0,0][1080,2340]", cls="FrameLayout", id="android:id/content")
    start = f"am start -S {PKG}/.MainActivity"
    with fake_phone() as phone:
        phone.focus, phone.screens = [home, home, [], [APP]], [None, blank, blank, *phone.screens]
        assert android("launch").splitlines() == ["[0,0][1080,2340] FrameLayout", '[40,100][1040,200] TextView "Welcome"']
        assert phone.done == [start]

        phone.screens = [blank]
        assert android("launch", "--timeout", "20") == f"error: {PKG} did not show its first screen within 20 s. It is in front, but shows no text or button."
        phone.screens = [node("[0,0][1080,2340]", node("[900,60][1040,200]", cls="ImageButton", clickable="true"), cls="FrameLayout")]
        assert android("launch").endswith("ImageButton clickable")  # a first screen of icons only
        phone.focus = [home, [("com.google.android.permissioncontroller", "x/GrantPermissionsActivity")]]
        phone.clock = 0
        assert "within 180 s" in (out := android("launch")) and "GrantPermissionsActivity" in out
        assert phone.clock < 200, "waited much longer than the timeout"

        phone.done.clear()
        for wins in ([("com.android.systemui", "NotificationShade")], []):
            phone.focus = [wins]
            assert android("launch").startswith("error: Nothing was started: the device is locked")
        phone.focus, phone.icons = [home], ""
        assert "is not installed on FAKE123" in android("launch")
        assert phone.done == []  # nothing was started

        phone.icons, phone.says = f"{PKG}/.MainActivity", "Starting: Intent { }\nError type 3\nError: Activity class does not exist.\n"
        assert android("launch") == "error: Error type 3 Error: Activity class does not exist."


def test_android_launch_can_open_a_link_but_only_in_the_app() -> None:
    url = "exp+my-app://expo-development-client/?url=http%3A%2F%2F127.0.0.1%3A8081&disableOnboarding=1"
    with fake_phone() as phone:
        q.CONFIG_FILE.write_text(json.dumps({"android": {"serial": "FAKE123", "package": PKG, "start_url": url}}))
        assert "Welcome" in android("launch")
        assert phone.done == [f"am start -S -n {PKG}/.MainActivity -a android.intent.action.VIEW -d '{url}'"]


def test_android_screenshot_only_writes_images_below_the_runs_folder() -> None:
    with fake_phone() as phone:
        (q.LOCAL_DIR / "runs/20260101-120000").mkdir(parents=True)
        phone.image = b"[Warning] Multiple displays were found\n" + phone.image
        assert android("screenshot", "--filename", "20260101-120000/UC-1-bug.png") == "qa/local/runs/20260101-120000/UC-1-bug.png"
        assert (q.REPO_ROOT / "qa/local/runs/20260101-120000/UC-1-bug.png").read_bytes() == b"\x89PNG\r\n\x1a\n..."
        for name in ("../../roles.json", "../../../a.png", "20260101-120000/a.py", "no-such-run/a.png"):
            assert android("screenshot", "--filename", name).startswith("error: "), name
        phone.image = b"Failed to take screenshot. Status: -1"
        assert android("screenshot", "--filename", "20260101-120000/b.png") == "error: No screenshot: Failed to take screenshot. Status: -1"
        assert sorted(f.name for f in q.REPO_ROOT.rglob("*.*") if f.is_file()) == ["UC-1-bug.png", "qa.config.json"]


def test_stack_ensure_has_nothing_to_do_for_an_app_without_a_server() -> None:
    use_tmp_repo()
    q.CONFIG_FILE.write_text(json.dumps({"app": {"base_url": "", "healthcheck_urls": []}}))
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        q.cmd_stack_ensure(SimpleNamespace(reset_db=False, timeout=1))
    assert json.loads(out.getvalue())["status"] == "already_up"


if __name__ == "__main__":
    for name, fn in list(globals().items()):
        if name.startswith("test_"):
            fn()
            print("ok", name)
