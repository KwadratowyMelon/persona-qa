#!/usr/bin/env python3
"""Persona-QA: Role-Playing Exploratory QA & Security Audit CLI (zero third-party dependencies).

Supports three pluggable documentation sources (local Markdown, GitHub Wiki, Azure DevOps Wiki)
and three pluggable bug trackers (GitHub Issues, Azure DevOps Boards, Local Markdown) configured
via qa/qa.config.json, backed by git-friendly JSONL + per-user local SQLite FTS5 search.
"""
from __future__ import annotations

import argparse
import base64
import datetime as dt
import getpass
import hashlib
import html
import json
import os
import random
import re
import shlex
import shutil
import socket
import sqlite3
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any

QA_DIR = Path(__file__).resolve().parent
REPO_ROOT = QA_DIR.parent
CONFIG_FILE = QA_DIR / "qa.config.json"
ROLES_FILE = QA_DIR / "roles.json"
USECASES_DIR = QA_DIR / "usecases"
USECASES_MD_DIR = QA_DIR / "usecases_md"
LOCAL_DIR = QA_DIR / "local"
DB_PATH = LOCAL_DIR / "usecases.db"
LOCAL_STATUS_MD = LOCAL_DIR / "STATUS.md"

ADO_RESOURCE_ID = "499b84ac-1321-427f-aa17-267ca6975798"

STOPWORDS = {
    "the", "a", "an", "on", "in", "to", "of", "for", "when", "is", "are", "not",
    "does", "do", "after", "before", "with", "from", "and", "or", "by", "at", "be",
    "it", "if", "can", "cannot", "unable", "while", "into", "get", "gets", "page",
    "view", "tab", "button", "menu", "user", "app", "application",
}

_ADO_TOKEN_CACHE: tuple[str, str] | None = None

# Everything /qa-generate and /qa-test need, pre-approved so runs never stop at a permission prompt (interactive)
# or a denial (headless -p). Paths are literal on purpose: the skills tell the agent to use literal qa/... paths
# so these prefixes match, and nothing broader is granted. The agent reads text other people can write, so nothing
# it may edit can be something it may also run: not qa_cli.py, not qa.config.json (start_command is a shell command).
# /qa-audit has to write and run files in qa/security/; those rules live in its SKILL.md, for that skill only.
CLAUDE_ALLOW = [
    "Edit(qa/local/*.json)",
    "Edit(qa/local/runs/**)",
    "Edit(qa/roles.json)",
    "Edit(qa/usecases_md/COVERAGE*.md)",  # written by /qa-generate; plain Markdown, never run
    "Bash(python qa/qa_cli.py:*)",
    "Bash(python3 qa/qa_cli.py:*)",
    "Bash(mkdir -p qa/*)",  # not "qa/:*": a ":*" only matches after a space, so that rule never matched a path
    "mcp__playwright",
]
# Runs any JavaScript in the MCP server's Node process ("RCE-equivalent" in its own description).
CLAUDE_DENY = ["mcp__playwright__browser_run_code_unsafe"]
# Rules that earlier versions installed, too broad or never matching; install-claude-settings takes them out again.
RETIRED_ALLOW = {
    "Edit(qa/**)",
    "Write(qa/**)",
    "Bash(mkdir -p qa/:*)",
    "Bash(cp -r .claude/skills/security-audit qa/security/:*)",
    "Bash(node qa/security/:*)",
    "Bash(npx -y skills add https://github.com/cloudflare/security-audit-skill:*)",
}
STEP_NUM_RE = re.compile(r"^\d+[\.\)]\s*")


# ---------------------------------------------------------------------------
# Configuration & Basic Helpers
# ---------------------------------------------------------------------------

def read_json(path: str | Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8-sig"))  # -sig: Windows PowerShell 5.1 saves UTF-8 with a BOM


def load_config() -> dict[str, Any]:
    defaults: dict[str, Any] = {
        "project_name": REPO_ROOT.name,
        "app": {
            "base_url": "http://localhost:3000",
            "healthcheck_urls": ["http://localhost:3000"],
            "auto_start_docker": True,
            "start_command": "docker compose up -d",
            "reset_command": "docker compose up -d --force-recreate",
            "startup_timeout_sec": 300,
            "test_id_attribute": "data-testid",
            "viewport": "1600x1000",
            "login": {"provision_command": ""},
            "ignored_console_patterns": [],
        },
        "android": {"serial": "", "package": "", "start_url": ""},  # serial and package set: /qa-test uses this app on this device, not a browser
        "manual": {
            "provider": "local",
            "local_path": "docs/manual",
            "github_wiki_repo": "",
            "azure_wiki_name": "",
            "azure_manual_root": "/User Manual",
        },
        "tracker": {
            "provider": "local",
            "github_repo": "",
            "local_bugs_dir": "qa/bugs",
            "azure_org": "",
            "azure_project": "",
            "azure_area_path": "",
            "azure_sprint_branch_prefix": "sprints/",
            "azure_iteration_prefix": "sprint-",
            "default_labels": ["qa-ai"],
        },
        "testing": {
            "default_count": 5,
            "cooldown_days": 7,
            # Reserved for tests (RFC 2606/6761): mail to them never reaches a real person.
            "safe_email_domains": ["example.com", "example.org", "example.net", "test", "invalid", "localhost"],
            "mail_catcher": False,  # true only when the app's outgoing mail goes to a catcher (Mailpit, MailHog...)
        },
        "security_audit": {"exclude_paths": ["tests", "e2e", "__tests__"], "allow_public_issues": False},
    }
    if not CONFIG_FILE.exists():
        return defaults
    raw = read_json(CONFIG_FILE)
    for k, v in raw.items():
        if isinstance(v, dict) and isinstance(defaults.get(k), dict):
            defaults[k].update(v)
        else:
            defaults[k] = v
    return defaults


def slugify(text: str) -> str:
    s = re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-")
    return s or "section"


def now_iso() -> str:
    return dt.datetime.now(dt.timezone.utc).astimezone().isoformat(timespec="seconds")


def git_out(*args: str, cwd: Path = REPO_ROOT) -> str:
    res = subprocess.run(
        ["git", *args],
        cwd=cwd,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
    )
    return res.stdout.strip()


def load_roles() -> dict[str, Any]:
    if not ROLES_FILE.exists():
        return {"default_password": "changeme", "roles": []}
    return read_json(ROLES_FILE)


def roles_by_id() -> dict[str, dict[str, Any]]:
    return {r["id"]: r for r in load_roles().get("roles", [])}


# ---------------------------------------------------------------------------
# SQLite + FTS5 + JSONL + Markdown Store
# ---------------------------------------------------------------------------

SCHEMA_SQL = """
PRAGMA journal_mode=WAL;

CREATE TABLE IF NOT EXISTS use_cases (
    id TEXT PRIMARY KEY,
    chapter TEXT NOT NULL,
    doc_path TEXT NOT NULL,
    section_number TEXT NOT NULL,
    section_title TEXT NOT NULL,
    manual_pages TEXT DEFAULT '',
    role TEXT NOT NULL,
    role_title TEXT NOT NULL,
    test_account TEXT NOT NULL,
    title TEXT NOT NULL,
    type TEXT NOT NULL,
    priority TEXT NOT NULL DEFAULT 'P2',
    preconditions TEXT NOT NULL,
    steps TEXT NOT NULL,
    expected_result TEXT NOT NULL,
    tags TEXT NOT NULL DEFAULT '[]',
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    last_tested TEXT,
    last_result TEXT,
    last_run_by TEXT,
    last_notes TEXT,
    run_count INTEGER NOT NULL DEFAULT 0,
    fail_count INTEGER NOT NULL DEFAULT 0
);

CREATE INDEX IF NOT EXISTS idx_uc_role ON use_cases(role);
CREATE INDEX IF NOT EXISTS idx_uc_chapter ON use_cases(chapter);
CREATE INDEX IF NOT EXISTS idx_uc_last_tested ON use_cases(last_tested);
CREATE INDEX IF NOT EXISTS idx_uc_priority ON use_cases(priority);
CREATE INDEX IF NOT EXISTS idx_uc_type ON use_cases(type);

CREATE VIRTUAL TABLE IF NOT EXISTS use_cases_fts USING fts5(
    id, chapter, section_title, role, role_title, title,
    preconditions, steps, expected_result, tags
);

CREATE TABLE IF NOT EXISTS test_runs (
    run_id INTEGER PRIMARY KEY AUTOINCREMENT,
    uc_id TEXT NOT NULL,
    tested_at TEXT NOT NULL,
    result TEXT NOT NULL,
    role TEXT NOT NULL,
    account TEXT NOT NULL,
    duration_sec REAL,
    notes TEXT,
    screenshots TEXT DEFAULT '[]',
    bug_ids TEXT DEFAULT '[]',
    doc_updates TEXT DEFAULT '[]',
    git_branch TEXT,
    git_commit TEXT,
    tester TEXT
);

CREATE TABLE IF NOT EXISTS local_bugs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    external_id TEXT,
    tracker_action TEXT NOT NULL,
    external_url TEXT,
    uc_id TEXT,
    role TEXT,
    title TEXT NOT NULL,
    severity TEXT NOT NULL,
    priority INTEGER NOT NULL,
    iteration TEXT DEFAULT '',
    repro_steps TEXT NOT NULL,
    expected TEXT NOT NULL,
    actual TEXT NOT NULL,
    screenshot_path TEXT,
    created_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS local_vulnerabilities (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    audit_dir TEXT,
    finding_key TEXT,
    external_id TEXT,
    tracker_action TEXT,
    external_url TEXT,
    title TEXT NOT NULL,
    severity TEXT NOT NULL,
    category TEXT,
    file_path TEXT,
    line_range TEXT,
    summary TEXT,
    remediation TEXT,
    created_at TEXT NOT NULL
);
"""


def migrate_db(conn: sqlite3.Connection) -> None:
    """Add the columns an older persona-qa version did not have, so an upgrade keeps the local test history."""
    for table, body in re.findall(r"CREATE TABLE IF NOT EXISTS (\w+) \((.*?)\n\);", SCHEMA_SQL, re.S):
        have = {r[1] for r in conn.execute(f"PRAGMA table_info({table})")}
        if not have:
            continue  # created below with the full schema
        for line in body.strip().splitlines():
            name, decl = line.strip().rstrip(",").split(" ", 1)
            if name not in have:
                # ADD COLUMN cannot add NOT NULL without a default or a key; rows get the default instead.
                decl = re.sub(r"NOT NULL|PRIMARY KEY|AUTOINCREMENT", "", decl).strip()
                if "DEFAULT" not in decl and decl.startswith("TEXT"):
                    decl += " DEFAULT ''"
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {name} {decl}")


def open_db() -> sqlite3.Connection:
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    migrate_db(conn)
    conn.executescript(SCHEMA_SQL)
    return conn


def load_all_jsonl() -> list[dict[str, Any]]:
    USECASES_DIR.mkdir(parents=True, exist_ok=True)
    records: dict[str, dict[str, Any]] = {}
    for p in sorted(USECASES_DIR.glob("*.jsonl")):
        for line_no, raw in enumerate(p.read_text(encoding="utf-8").splitlines(), start=1):
            raw = raw.strip()
            if not raw:
                continue
            try:
                obj = json.loads(raw)
            except json.JSONDecodeError as exc:
                raise RuntimeError(f"Invalid JSON in {p.name}:{line_no}: {exc}") from exc
            records[obj["id"]] = obj
    return [records[k] for k in sorted(records)]


def write_all_jsonl(records: list[dict[str, Any]]) -> None:
    """Rewrite qa/usecases/ from all records. Chapters whose names give one slug ("Q&A", "Q / A") share a file."""
    USECASES_DIR.mkdir(parents=True, exist_ok=True)
    by_file: dict[str, list[dict[str, Any]]] = {}
    for r in records:
        by_file.setdefault(f"{slugify(r['chapter'])}.jsonl", []).append(r)
    for name, recs in by_file.items():
        recs.sort(key=lambda r: (r["chapter"], r.get("section_number", ""), r["id"]))
        tmp = USECASES_DIR / (name + ".tmp")
        tmp.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in recs), encoding="utf-8", newline="\n")
        os.replace(tmp, USECASES_DIR / name)
    for p in USECASES_DIR.glob("*.jsonl"):
        if p.name not in by_file:
            p.unlink()  # every record moved to another chapter; the old copies would win over the new ones on the next load


def sync_db(conn: sqlite3.Connection | None = None) -> dict[str, int]:
    own_conn = conn is None
    if own_conn:
        conn = open_db()
    assert conn is not None
    records = load_all_jsonl()
    rmap = roles_by_id()
    seen_ids: set[str] = set()
    inserted, updated = 0, 0

    for r in records:
        uid = r["id"]
        seen_ids.add(uid)
        ri = rmap.get(r["role"], {})
        role_title = r.get("role_title") or ri.get("title") or r["role"]
        test_account = r.get("test_account") or ri.get("test_account") or "admin"
        doc_path = r.get("doc_path") or r.get("wiki_path") or r["chapter"]
        pre_json = json.dumps(r.get("preconditions", []) if isinstance(r.get("preconditions"), list) else [str(r.get("preconditions", ""))], ensure_ascii=False)
        steps_json = json.dumps(r.get("steps", []) if isinstance(r.get("steps"), list) else [str(r.get("steps", ""))], ensure_ascii=False)
        tags_json = json.dumps(r.get("tags", []), ensure_ascii=False)
        ts = now_iso()

        existing = conn.execute("SELECT id FROM use_cases WHERE id = ?", (uid,)).fetchone()
        if existing is None:
            conn.execute(
                """
                INSERT INTO use_cases (
                    id, chapter, doc_path, section_number, section_title, manual_pages,
                    role, role_title, test_account, title, type, priority,
                    preconditions, steps, expected_result, tags, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    uid, r["chapter"], doc_path, str(r.get("section_number", "1")), r["section_title"],
                    str(r.get("manual_pages", "")), r["role"], role_title, test_account, r["title"],
                    r.get("type", "happy_path"), r.get("priority", "P2"), pre_json, steps_json,
                    r["expected_result"], tags_json, r.get("created_at", ts), r.get("updated_at", ts),
                ),
            )
            inserted += 1
            # A use case that comes back (e.g. after a branch switch) gets its history back from test_runs.
            runs = conn.execute("SELECT tested_at, result, tester, notes FROM test_runs WHERE uc_id = ? ORDER BY tested_at, run_id", (uid,)).fetchall()
            if runs:
                last = runs[-1]
                conn.execute(
                    "UPDATE use_cases SET last_tested = ?, last_result = ?, last_run_by = ?, last_notes = ?, run_count = ?, fail_count = ? WHERE id = ?",
                    (last[0], last[1], last[2], last[3], len(runs), sum(r[1] == "fail" for r in runs), uid),
                )
        else:
            conn.execute(
                """
                UPDATE use_cases SET
                    chapter = ?, doc_path = ?, section_number = ?, section_title = ?,
                    manual_pages = ?, role = ?, role_title = ?, test_account = ?,
                    title = ?, type = ?, priority = ?, preconditions = ?, steps = ?,
                    expected_result = ?, tags = ?, updated_at = ?
                WHERE id = ?
                """,
                (
                    r["chapter"], doc_path, str(r.get("section_number", "1")), r["section_title"],
                    str(r.get("manual_pages", "")), r["role"], role_title, test_account, r["title"],
                    r.get("type", "happy_path"), r.get("priority", "P2"), pre_json, steps_json,
                    r["expected_result"], tags_json, r.get("updated_at", ts), uid,
                ),
            )
            updated += 1

    db_ids = {row["id"] for row in conn.execute("SELECT id FROM use_cases").fetchall()}
    removed_ids = db_ids - seen_ids
    if removed_ids:
        conn.executemany("DELETE FROM use_cases WHERE id = ?", [(i,) for i in removed_ids])

    conn.execute("DELETE FROM use_cases_fts")
    conn.execute(
        """
        INSERT INTO use_cases_fts (
            id, chapter, section_title, role, role_title, title,
            preconditions, steps, expected_result, tags
        )
        SELECT id, chapter, section_title, role, role_title, title,
               preconditions, steps, expected_result, tags
        FROM use_cases
        """
    )
    conn.commit()
    export_local_status(conn)
    if own_conn:
        conn.close()
    return {"total": len(records), "inserted": inserted, "updated": updated, "removed": len(removed_ids)}


def export_local_status(conn: sqlite3.Connection) -> None:
    rows = conn.execute(
        """
        SELECT id, chapter, section_number, section_title, role, priority, type,
               title, last_tested, last_result, run_count
        FROM use_cases ORDER BY chapter, section_number, id
        """
    ).fetchall()
    tested = sum(1 for r in rows if r["last_tested"])
    passed = sum(1 for r in rows if r["last_result"] == "pass")
    failed = sum(1 for r in rows if r["last_result"] == "fail")
    lines = [
        "# Local QA Test Execution Status (per-user, gitignored)",
        "",
        f"Updated: `{now_iso()}` | Total: **{len(rows)}** | Tested locally: **{tested}** (Pass: **{passed}**, Fail: **{failed}**)",
        "",
        "| ID | Last Tested | Result | Runs | Role | Prio | Type | Section | Title |",
        "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for r in rows:
        lines.append(
            f"| `{r['id']}` | `{r['last_tested'] or 'never'}` | {(r['last_result'] or '-').upper()} | "
            f"{r['run_count']} | `{r['role']}` | {r['priority']} | `{r['type']}` | "
            f"{r['chapter']} / {r['section_title']} | {r['title']} |"
        )
    LOCAL_DIR.mkdir(parents=True, exist_ok=True)
    LOCAL_STATUS_MD.write_text("\n".join(lines) + "\n", encoding="utf-8", newline="\n")


def export_markdown() -> dict[str, Any]:
    cfg = load_config()
    USECASES_MD_DIR.mkdir(parents=True, exist_ok=True)
    records = load_all_jsonl()
    by_chapter: dict[str, list[dict[str, Any]]] = {}
    by_role: dict[str, int] = {}
    for r in records:
        by_chapter.setdefault(r["chapter"], []).append(r)
        by_role[r["role"]] = by_role.get(r["role"], 0) + 1

    index_lines = [
        f"# {cfg['project_name']} — Role-Playing QA Use Case Catalog",
        "",
        f"Total use cases: **{len(records)}** across **{len(by_chapter)}** manual chapters and **{len(by_role)}** personas.",
        "",
        "> Search with `python qa/qa_cli.py query --search \"...\" --role ...` or SQL with `python qa/qa_cli.py sql \"SELECT ...\"`.",
        "> Personal `last_tested` timestamps live in `qa/local/usecases.db` and `qa/local/STATUS.md` (gitignored).",
        "",
        "## Chapters",
        "",
        "| Chapter | Doc Source | Sections | Use Cases | File |",
        "| --- | --- | --- | --- | --- |",
    ]

    md_files: dict[str, list[str]] = {}
    for chapter in sorted(by_chapter):
        crecs = sorted(by_chapter[chapter], key=lambda x: (x.get("section_number", ""), x["id"]))
        slug = slugify(chapter)
        doc_path = crecs[0].get("doc_path") or crecs[0].get("wiki_path") or chapter
        sections = sorted({(r.get("section_number", ""), r["section_title"]) for r in crecs})
        index_lines.append(f"| **{chapter}** | `{doc_path}` | {len(sections)} | {len(crecs)} | [{slug}.md](./{slug}.md) |")

        ch_lines = [
            f"# {chapter} — Persona QA Use Cases",
            "",
            f"- **Doc Source**: `{doc_path}`",
            f"- **Total Use Cases**: {len(crecs)} ({len(sections)} sections)",
            "",
        ]
        by_sec: dict[tuple[str, str], list[dict[str, Any]]] = {}
        for r in crecs:
            by_sec.setdefault((str(r.get("section_number", "")), r["section_title"]), []).append(r)

        for (sec_num, sec_title), srecs in sorted(by_sec.items()):
            pages = next((r.get("manual_pages") for r in srecs if r.get("manual_pages")), "")
            pg_suffix = f" *(p. {pages})*" if pages else ""
            prefix = f"{sec_num} " if sec_num else ""
            ch_lines.extend([f"## {prefix}{sec_title}{pg_suffix}", ""])
            for r in srecs:
                ch_lines.extend([
                    f"### `{r['id']}` — {r['title']}",
                    "",
                    f"- **Role**: {r.get('role_title', r['role'])} (`{r['role']}`, login: `{r.get('test_account', '-')}`)",
                    f"- **Type**: `{r.get('type', 'happy_path')}` | **Priority**: `{r.get('priority', 'P2')}`"
                    + (f" | **Tags**: {', '.join(f'`{t}`' for t in r.get('tags', []))}" if r.get("tags") else ""),
                ])
                pre = r.get("preconditions") or []
                if isinstance(pre, str):
                    pre = [pre]
                if pre:
                    ch_lines.append("- **Preconditions**:")
                    ch_lines.extend(f"  - {p}" for p in pre)
                steps = r.get("steps") or []
                if isinstance(steps, str):
                    steps = [steps]
                ch_lines.append("- **Steps**:")
                for idx, st in enumerate(steps, start=1):
                    ch_lines.append(f"  {idx}. {STEP_NUM_RE.sub('', str(st).strip())}")
                ch_lines.extend([f"- **Expected Result**: {r['expected_result']}", ""])

        md_files.setdefault(f"{slug}.md", []).append("\n".join(ch_lines).rstrip() + "\n")

    for name, parts in md_files.items():
        (USECASES_MD_DIR / name).write_text("\n".join(parts), encoding="utf-8", newline="\n")
    for p in USECASES_MD_DIR.glob("*.md"):
        if p.name not in md_files and p.read_text(encoding="utf-8", errors="replace").split("\n", 1)[0].endswith("— Persona QA Use Cases"):
            p.unlink()  # our own export of a chapter that no longer exists

    index_lines.extend(["", "## Coverage by Role", "", "| Role ID | Role Title | Default Login | Use Cases |", "| --- | --- | --- | --- |"])
    rmap = roles_by_id()
    for role_id, cnt in sorted(by_role.items(), key=lambda kv: (-kv[1], kv[0])):
        ri = rmap.get(role_id, {})
        index_lines.append(f"| `{role_id}` | {ri.get('title', role_id)} | `{ri.get('test_account', '-')}` | {cnt} |")
    (USECASES_MD_DIR / "INDEX.md").write_text("\n".join(index_lines) + "\n", encoding="utf-8", newline="\n")
    return {"chapters": len(by_chapter), "use_cases": len(records), "files": list(md_files)}


def row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
    d = dict(row)
    for k in ("preconditions", "steps", "tags"):
        if isinstance(d.get(k), str):
            try:
                d[k] = json.loads(d[k])
            except json.JSONDecodeError:
                pass
    return d


# ---------------------------------------------------------------------------
# Documentation Providers: Local Markdown, GitHub Wiki, Azure DevOps Wiki
# ---------------------------------------------------------------------------

def split_markdown_into_leaf_sections(chapter_title: str, doc_path: str, chap_idx: int, content: str) -> list[dict[str, Any]]:
    lines = content.splitlines()
    heading_re = re.compile(r"^(#{1,4})\s+(.+?)\s*$")
    stack: list[tuple[int, str]] = []
    counters = [0, 0, 0, 0]
    sections: list[dict[str, Any]] = []
    cur_buf: list[str] = []
    cur_meta: dict[str, Any] = {
        "section_number": f"{chap_idx}.0",
        "section_title": f"{chapter_title} (Overview)",
    }

    def flush() -> None:
        text = "\n".join(cur_buf).strip()
        if text:
            imgs = re.findall(r"!\[[^\]]*\]\(([^)]+)\)", text)
            sections.append(
                {
                    "chapter": chapter_title,
                    "doc_path": doc_path,
                    "section_number": cur_meta["section_number"],
                    "section_title": cur_meta["section_title"],
                    "image_count": len(imgs),
                    "content": text,
                }
            )

    fence: str | None = None
    for line in lines:
        fm = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fm and (fence is None or fm.group(1)[0] == fence):
            fence = None if fence else fm.group(1)[0]
        m = None if fence or fm else heading_re.match(line)
        if m and len(m.group(1)) == 1:
            # The page title: text under it is the chapter overview, and it is not a numbered section.
            flush()
            cur_buf, stack = [], []
            cur_meta = {"section_number": f"{chap_idx}.0", "section_title": f"{chapter_title} (Overview)"}
        elif m:
            flush()
            cur_buf = []
            lvl, htitle = len(m.group(1)), m.group(2).strip()
            while stack and stack[-1][0] >= lvl:
                stack.pop()
            stack.append((lvl, htitle))
            rel_idx = max(0, min(3, lvl - 2))
            counters[rel_idx] += 1
            for j in range(rel_idx + 1, 4):
                counters[j] = 0
            nums = [str(chap_idx)] + [str(c) for c in counters[: rel_idx + 1] if c > 0]
            cur_meta = {
                "section_number": ".".join(nums),
                "section_title": " > ".join(t for _, t in stack),
            }
        else:
            cur_buf.append(line)
    flush()
    return sections


def insert_ai_doc_block(current: str, title: str, body_text: str, under_heading: str | None, uc_id: str | None, img_md: str) -> str | None:
    def norm(s: str) -> str:
        return re.sub(r"\s+", " ", s.replace("*(Added by QA-AI)*", "")).strip().lower()

    # Only an existing heading with the same title counts as "already documented";
    # the word merely appearing in the page text does not.
    headings = {norm(h) for h in re.findall(r"^#{1,6}\s+(.+?)\s*$", current, re.M)}
    if norm(title) in headings:
        return None
    today = dt.date.today().isoformat()
    uc_tag = f" | Discovered during `{uc_id}`" if uc_id else ""
    quoted = "\n".join(f"> {ln}" if ln.strip() else ">" for ln in body_text.splitlines())
    ai_block = f"### {title} *(Added by QA-AI)*\n\n> **[Added by QA-AI — {today}{uc_tag}]**\n{quoted}{img_md}\n"

    if under_heading:
        lines = current.splitlines()
        target_norm = under_heading.strip().lower()
        insert_at, target_lvl = None, 2
        for i, ln in enumerate(lines):
            m = re.match(r"^(#{1,4})\s+(.+?)\s*$", ln)
            if not m:
                continue
            lvl, htxt = len(m.group(1)), m.group(2).strip().lower()
            if insert_at is None and target_norm in htxt:
                target_lvl = lvl
                insert_at = len(lines)
            elif insert_at is not None and lvl <= target_lvl:
                insert_at = i
                break
        if insert_at is not None:
            new_lines = lines[:insert_at] + ["", ai_block.rstrip(), ""] + lines[insert_at:]
            return re.sub(r"\n{3,}", "\n\n", "\n".join(new_lines)).strip() + "\n"
    return current.rstrip() + "\n\n" + ai_block


def ensure_github_wiki_clone(cfg: dict[str, Any]) -> Path:
    repo_slug = cfg["manual"].get("github_wiki_repo") or cfg["tracker"].get("github_repo")
    if not repo_slug:
        remote = git_out("remote", "get-url", "origin")
        m = re.search(r"github\.com[:/]([^/]+/[^/.]+)", remote)
        if not m:
            raise RuntimeError("Set manual.github_wiki_repo ('owner/repo') in qa/qa.config.json.")
        repo_slug = m.group(1)
    wiki_dir = LOCAL_DIR / "github-wiki"
    if (wiki_dir / ".git").exists():
        subprocess.run(["git", "pull", "--ff-only"], cwd=wiki_dir, capture_output=True)
    else:
        wiki_dir.parent.mkdir(parents=True, exist_ok=True)
        url = f"https://github.com/{repo_slug}.wiki.git"
        res = subprocess.run(["git", "clone", url, str(wiki_dir)], capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            raise RuntimeError(f"Failed to clone GitHub Wiki {url}: {res.stderr.strip()}")
    return wiki_dir


# --- Azure DevOps Auth & HTTP ---

def find_az() -> str:
    if os.environ.get("AZ_CLI_PATH") and Path(os.environ["AZ_CLI_PATH"]).exists():
        return os.environ["AZ_CLI_PATH"]
    found = shutil.which("az") or shutil.which("az.cmd") or shutil.which("az.bat")
    if found:
        return found
    for c in (
        Path(r"C:\Program Files\Microsoft SDKs\Azure\CLI2\wbin\az.cmd"),
        Path(r"C:\Program Files (x86)\Microsoft SDKs\Azure\CLI2\wbin\az.cmd"),
        Path("/opt/homebrew/bin/az"),
        Path("/usr/local/bin/az"),
        Path("/usr/bin/az"),
        Path.home() / ".azcli" / "Scripts" / "az.bat",
        Path.home() / ".azcli" / "bin" / "az",
    ):
        if c.exists():
            return str(c)
    raise RuntimeError("Azure CLI ('az') not found and AZURE_DEVOPS_EXT_PAT is not set.")


def ado_auth_header() -> str:
    global _ADO_TOKEN_CACHE
    if _ADO_TOKEN_CACHE:
        return f"{_ADO_TOKEN_CACHE[0]} {_ADO_TOKEN_CACHE[1]}"
    pat = os.environ.get("AZURE_DEVOPS_EXT_PAT") or os.environ.get("ADO_PAT")
    if pat:
        b64 = base64.b64encode(f":{pat}".encode("utf-8")).decode("ascii")
        _ADO_TOKEN_CACHE = ("Basic", b64)
        return f"Basic {b64}"
    az = find_az()
    res = subprocess.run(
        [az, "account", "get-access-token", "--resource", ADO_RESOURCE_ID, "--query", "accessToken", "-o", "tsv"],
        capture_output=True,
        text=True, encoding="utf-8", errors="replace",
    )
    if res.returncode != 0 or not res.stdout.strip():
        raise RuntimeError("Not logged into Azure CLI. Run: az login --use-device-code --allow-no-subscriptions")
    tok = res.stdout.strip()
    _ADO_TOKEN_CACHE = ("Bearer", tok)
    return f"Bearer {tok}"


def ado_request(
    cfg: dict[str, Any],
    path_or_url: str,
    *,
    method: str = "GET",
    body: Any = None,
    content_type: str = "application/json",
    extra_headers: dict[str, str] | None = None,
    return_headers: bool = False,
) -> Any:
    org = cfg["tracker"]["azure_org"].rstrip("/")
    proj = cfg["tracker"]["azure_project"]
    url = path_or_url if path_or_url.startswith("http") else f"{org}/{proj}{path_or_url}"
    headers = {"Authorization": ado_auth_header()}
    data: bytes | None = None
    if body is not None:
        headers["Content-Type"] = content_type
        if isinstance(body, (bytes, bytearray)):
            data = bytes(body)
        elif isinstance(body, str):
            data = body.encode("utf-8")
        else:
            data = json.dumps(body).encode("utf-8")
    if extra_headers:
        headers.update(extra_headers)
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=90) as resp:
            raw = resp.read().decode("utf-8", errors="replace")
            parsed = json.loads(raw) if raw.strip() else {}
            return (parsed, dict(resp.headers.items())) if return_headers else parsed
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"ADO HTTP {exc.code} on {method} {url}: {err_body[:800]}") from exc


def page_chapter_name(stem: str, text: str) -> str:
    """The page's own "# Title" outside code fences; else the file name ("user-settings" -> "User settings")."""
    fence = None
    for line in text.splitlines():
        fm = re.match(r"^\s*(`{3,}|~{3,})", line)
        if fm:
            fence = None if fence and fm.group(1).startswith(fence) else (fence or fm.group(1))
        elif not fence and (m := re.match(r"^#\s+(.+?)\s*#*\s*$", line)):
            return m.group(1)
    name = stem.replace("-", " ").replace("_", " ").strip()
    return name[:1].upper() + name[1:]


def cmd_manual_sections(args: argparse.Namespace) -> None:
    cfg = load_config()
    provider = cfg["manual"]["provider"]
    all_sections: list[dict[str, Any]] = []

    if provider in ("local", "github-wiki"):
        base = ensure_github_wiki_clone(cfg) if provider == "github-wiki" else (REPO_ROOT / cfg["manual"]["local_path"])
        if not base.exists():
            raise RuntimeError(f"Manual path does not exist: {base}")
        files = [base] if base.is_file() else sorted(p for p in base.rglob("*.md") if p.name.lower() not in ("_sidebar.md", "_footer.md"))
        for idx, fpath in enumerate(files, start=1):
            text = fpath.read_text(encoding="utf-8")
            chapter = page_chapter_name(fpath.stem, text)
            if args.chapter and args.chapter.lower() not in chapter.lower():
                continue
            rel = fpath.relative_to(REPO_ROOT).as_posix() if provider == "local" else fpath.name
            all_sections.extend(split_markdown_into_leaf_sections(chapter, rel, idx, text))
    elif provider == "azure-wiki":
        wiki = cfg["manual"]["azure_wiki_name"]
        root = cfg["manual"].get("azure_manual_root", "/User Manual")
        q = urllib.parse.urlencode({"path": root, "recursionLevel": "full", "includeContent": "true", "api-version": "7.1"})
        tree = ado_request(cfg, f"/_apis/wiki/wikis/{wiki}/pages?{q}")

        def flatten(page: dict[str, Any]) -> list[dict[str, Any]]:
            # Pre-order, so a manual without nested pages keeps its old chapter numbering.
            out: list[dict[str, Any]] = []
            for sp in sorted(page.get("subPages") or [], key=lambda p: p.get("order", 999)):
                out += [sp, *flatten(sp)]
            return out

        subpages = flatten(tree)
        if not subpages and tree.get("content"):
            subpages = [tree]
        for idx, sp in enumerate(subpages, start=1):
            sp_path = sp["path"]
            chapter = sp_path.rsplit("/", 1)[-1]
            if args.chapter and args.chapter.lower() not in chapter.lower():
                continue
            pq = urllib.parse.urlencode({"path": sp_path, "recursionLevel": "none", "includeContent": "true", "api-version": "7.1"})
            pdata = ado_request(cfg, f"/_apis/wiki/wikis/{wiki}/pages?{pq}")
            all_sections.extend(split_markdown_into_leaf_sections(chapter, sp_path, idx, pdata.get("content") or ""))
    else:
        raise RuntimeError(f"Unsupported manual.provider: {provider}")

    print(json.dumps({"provider": provider, "section_count": len(all_sections), "sections": all_sections}, indent=2, ensure_ascii=False))


def path_inside(base: Path, rel: str) -> Path:
    """Resolve a --page argument, refusing anything that escapes `base` (e.g. '../../.bashrc')."""
    target = (base / rel).resolve()
    if not target.is_relative_to(base.resolve()):
        raise RuntimeError(f"Page path escapes {base}: {rel}")
    return target


def local_manual_page(cfg: dict[str, Any], page: str) -> Path:
    """A page of the local manual, and no other file: manual-update must not write to CLAUDE.md or qa/qa_cli.py."""
    target = path_inside(REPO_ROOT, page)
    manual = (REPO_ROOT / cfg["manual"]["local_path"]).resolve()
    if target != manual and not (target.is_relative_to(manual) and target.suffix.lower() == ".md"):
        raise RuntimeError(f"Not a Markdown page of the manual ({cfg['manual']['local_path']}): {page}")
    return target


def cmd_manual_read(args: argparse.Namespace) -> None:
    cfg = load_config()
    provider = cfg["manual"]["provider"]
    if provider == "local":
        target = local_manual_page(cfg, args.page)
        print(target.read_text(encoding="utf-8"))
    elif provider == "github-wiki":
        wiki_dir = ensure_github_wiki_clone(cfg)
        fname = args.page if args.page.endswith(".md") else f"{args.page}.md"
        print(path_inside(wiki_dir, fname).read_text(encoding="utf-8"))
    elif provider == "azure-wiki":
        wiki = cfg["manual"]["azure_wiki_name"]
        q = urllib.parse.urlencode({"path": args.page, "recursionLevel": "none", "includeContent": "true", "api-version": "7.1"})
        pdata = ado_request(cfg, f"/_apis/wiki/wikis/{wiki}/pages?{q}")
        print(pdata.get("content") or "")


def page_arg(page: str) -> str:
    """Undo Git Bash's path rewriting of --page values.

    Claude Code runs commands through Git Bash on Windows, which turns an argument like "/User Manual/Orders"
    into "C:/Program Files/Git/User Manual/Orders" before Python sees it; the wiki then answers 404.
    """
    if os.environ.get("MSYSTEM") and re.match(r"^[A-Za-z]:[\\/]", page):
        try:
            root = subprocess.run(["cygpath", "-m", "/"], capture_output=True, text=True).stdout.strip().rstrip("/")
        except OSError:
            root = ""
        norm = page.replace("\\", "/")
        if root and norm.lower().startswith(root.lower() + "/"):
            return norm[len(root):]
    return page


def cmd_manual_update(args: argparse.Namespace) -> None:
    cfg = load_config()
    provider = cfg["manual"]["provider"]
    body_text = Path(args.content_file).read_text(encoding="utf-8").strip() if args.content_file else (args.content or "").strip()
    if not body_text:
        raise RuntimeError("Provide --content or --content-file.")
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")

    if provider in ("local", "github-wiki"):
        wiki_dir = ensure_github_wiki_clone(cfg) if provider == "github-wiki" else None
        if provider == "github-wiki":
            assert wiki_dir is not None
            fname = args.page if args.page.endswith(".md") else f"{args.page}.md"
            target = path_inside(wiki_dir, fname)
            assets_dir = wiki_dir / "assets"
        else:
            target = local_manual_page(cfg, args.page)
            assets_dir = target.parent / "assets"

        current = target.read_text(encoding="utf-8") if target.exists() else f"# {args.page}\n"
        img_md = ""
        if args.screenshot and Path(args.screenshot).exists():
            assets_dir.mkdir(parents=True, exist_ok=True)
            src = Path(args.screenshot)
            att_name = f"qa-ai-{stamp}-{slugify(src.stem)}{src.suffix or '.png'}"
            shutil.copy2(src, assets_dir / att_name)
            img_md = f"\n\n![{args.title}](./assets/{att_name})"

        updated = insert_ai_doc_block(current, args.title, body_text, args.under_heading, args.uc_id, img_md)
        if updated is None:
            print(json.dumps({"status": "skipped_duplicate", "page": args.page, "title": args.title}, indent=2))
            return
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(updated, encoding="utf-8", newline="\n")

        if provider == "github-wiki" and wiki_dir is not None:
            subprocess.run(["git", "add", "-A"], cwd=wiki_dir, check=True)
            subprocess.run(["git", "commit", "-m", f"QA-AI: Document '{args.title}'"], cwd=wiki_dir, check=True)
            subprocess.run(["git", "push"], cwd=wiki_dir, check=True)
        print(json.dumps({"status": "updated", "provider": provider, "page": str(target), "title": args.title}, indent=2))

    elif provider == "azure-wiki":
        wiki = cfg["manual"]["azure_wiki_name"]
        pq = urllib.parse.urlencode({"path": args.page, "recursionLevel": "none", "includeContent": "true", "api-version": "7.1"})
        page, headers = ado_request(cfg, f"/_apis/wiki/wikis/{wiki}/pages?{pq}", return_headers=True)
        etag = headers.get("ETag") or headers.get("etag") or ""
        img_md = ""
        if args.screenshot and Path(args.screenshot).exists():
            src = Path(args.screenshot)
            att_name = f"qa-ai-{stamp}-{slugify(src.stem)}{src.suffix or '.png'}"
            aq = urllib.parse.urlencode({"name": att_name, "api-version": "7.1"})
            ado_request(
                cfg,
                f"/_apis/wiki/wikis/{wiki}/attachments?{aq}",
                method="PUT",
                body=base64.b64encode(src.read_bytes()),
                content_type="application/octet-stream",
            )
            img_md = f"\n\n![{args.title}](/.attachments/{att_name} =650x)"
        updated = insert_ai_doc_block(page.get("content") or "", args.title, body_text, args.under_heading, args.uc_id, img_md)
        if updated is None:
            print(json.dumps({"status": "skipped_duplicate", "page": args.page, "title": args.title}, indent=2))
            return
        uq = urllib.parse.urlencode({"path": args.page, "comment": f"QA-AI: Document '{args.title}'", "api-version": "7.1"})
        res = ado_request(
            cfg,
            f"/_apis/wiki/wikis/{wiki}/pages?{uq}",
            method="PUT",
            body={"content": updated},
            extra_headers={"If-Match": etag},
        )
        print(json.dumps({"status": "updated", "provider": provider, "page": args.page, "remoteUrl": (res.get("page") or res).get("remoteUrl")}, indent=2))


# ---------------------------------------------------------------------------
# Issue Tracker Providers: GitHub Issues, Azure DevOps Boards, Local Markdown
# ---------------------------------------------------------------------------

def tokenize_title(text: str) -> set[str]:
    return set(re.findall(r"[a-z0-9]{2,}", text.lower())) - STOPWORDS


def title_similarity(a: str, b: str) -> float:
    # Plain Jaccard. The old containment bonus made any short title ("Search crash")
    # a duplicate of every longer title that contained its words.
    ta, tb = tokenize_title(a), tokenize_title(b)
    if not ta or not tb:
        return 0.0
    return len(ta & tb) / len(ta | tb)


def detect_ado_sprint(cfg: dict[str, Any], override: str | None = None) -> str:
    proj = cfg["tracker"]["azure_project"]
    if override:
        return override if "\\" in override else f"{proj}\\{override}"
    prefix = cfg["tracker"].get("azure_sprint_branch_prefix", "sprints/")
    iter_prefix = cfg["tracker"].get("azure_iteration_prefix", "sprint-")
    try:
        subprocess.run(["git", "fetch", "origin", "--quiet"], cwd=REPO_ROOT, capture_output=True, timeout=15)
    except subprocess.TimeoutExpired:
        pass  # slow network: fall back to the sprint refs we already have rather than failing the bug report
    refs = git_out("for-each-ref", "--format=%(refname:short)", f"refs/remotes/origin/{prefix}", f"refs/heads/{prefix}").splitlines()

    ancestors: list[tuple[float, str]] = []
    for ref in refs:
        m = re.search(r"(\d+(?:\.\d+)?)$", ref.strip())
        if not m:
            continue
        num, lbl = float(m.group(1)), m.group(1)
        if subprocess.run(["git", "merge-base", "--is-ancestor", ref, "HEAD"], cwd=REPO_ROOT).returncode == 0:
            ancestors.append((num, lbl))
    if not ancestors:
        return proj
    best_lbl = max(ancestors, key=lambda x: x[0])[1]
    return f"{proj}\\{iter_prefix}{best_lbl}"


def dup_score(title: str, other_title: str, other_tags: set[str], marker_tag: str | None) -> float:
    """How likely an open QA-AI issue is the same bug (>= 0.62 means comment on it instead of filing a new one)."""
    sim = title_similarity(title, other_title)
    if marker_tag and marker_tag.startswith("sec:"):
        if marker_tag.lower() in other_tags:
            return 0.9 + sim / 10  # the same finding
        if not any(t.startswith(marker_tag[:12]) for t in other_tags):
            return 0.0  # "sec:" + 8 hex digits of the file: a finding in another file is another vulnerability
    return sim


def find_duplicate(title: str, issues: list[dict[str, Any]], marker_tag: str | None, same_as: str | None) -> tuple[dict[str, Any] | None, list[dict[str, Any]]]:
    """The open issue to comment on, and the ones to ask the caller about: same use case, or a title with a few words in common.

    The agent words one bug differently every time, one use case can have several bugs, and one bug can show up in several
    use cases. Title similarity cannot tell these apart (benchmark runs: from 0.11 for the same bug, up to 0.27 for
    different ones), but whoever saw the bug can.
    """
    if same_as and same_as.lower() == "new":
        return None, []
    if same_as:
        hit = next((i for i in issues if i["id"].lower() == same_as.lstrip("#").lower()), None)
        if not hit:
            raise RuntimeError(f'same_as "{same_as}" is not an open bug filed by Persona-QA. Use the id of one, or "new".')
        return hit, []
    # (same use case, similarity), most likely duplicates first
    scored = [((bool(marker_tag) and marker_tag.lower() in i["tags"], dup_score(title, i["title"], i["tags"], marker_tag)), i) for i in issues]
    (_, score), best = max(scored, key=lambda s: s[0][1], default=((False, 0.0), None))
    if score >= 0.62:
        return best, []
    if marker_tag and marker_tag.startswith("sec:"):
        return None, []  # the tag already says which finding it is, and vuln-report has nobody to ask
    return None, [i for s, i in sorted(scored, key=lambda s: s[0], reverse=True) if s[0] or s[1] >= 0.08][:10]


def open_qa_issues(cfg: dict[str, Any], qa_label: str) -> list[dict[str, Any]]:
    """The tracker's open issues with QA-AI's label, as {id, title, url, tags}. Issues filed by people are never duplicates."""
    provider = cfg["tracker"]["provider"]
    if provider == "github":
        repo_args = ["--repo", cfg["tracker"]["github_repo"]] if cfg["tracker"].get("github_repo") else []
        res = subprocess.run(
            ["gh", "issue", "list", *repo_args, "--state", "open", "--limit", "150", "--json", "number,title,labels,url",
             *(["--label", qa_label] if qa_label else [])],
            capture_output=True,
            text=True, encoding="utf-8", errors="replace",
        )
        found = json.loads(res.stdout) if res.returncode == 0 and res.stdout.strip() else []
        return [{"id": str(i["number"]), "title": i["title"], "url": i["url"], "tags": [lb["name"].lower() for lb in i["labels"]]} for i in found]

    if provider == "azure-devops":
        proj, org = cfg["tracker"]["azure_project"], cfg["tracker"]["azure_org"].rstrip("/")
        wiql = {
            "query": (
                f"SELECT [System.Id] FROM WorkItems WHERE [System.TeamProject] = '{proj}' "
                "AND [System.WorkItemType] = 'Bug' AND [System.State] NOT IN ('Closed', 'Removed') "
                + (f"AND [System.Tags] CONTAINS '{qa_label.replace(chr(39), chr(39) * 2)}' " if qa_label else "")
                + "ORDER BY [System.CreatedDate] DESC"
            )
        }
        wres = ado_request(cfg, "/_apis/wit/wiql?$top=150&api-version=7.1", method="POST", body=wiql)
        ids = [w["id"] for w in (wres.get("workItems") or [])][:150]
        if not ids:
            return []
        batch = ado_request(cfg, "/_apis/wit/workitemsbatch?api-version=7.1", method="POST",
                            body={"ids": ids, "fields": ["System.Id", "System.Title", "System.State", "System.Tags"]})
        return [{"id": str(it["id"]), "title": it["fields"].get("System.Title", ""), "url": f"{org}/{proj}/_workitems/edit/{it['id']}",
                 "tags": [t.strip().lower() for t in (it["fields"].get("System.Tags") or "").split(";")]} for it in batch.get("value") or []]

    issues = []
    for bf in sorted((REPO_ROOT / cfg["tracker"].get("local_bugs_dir", "qa/bugs")).glob("BUG-*.md")):
        txt = bf.read_text(encoding="utf-8")
        m = re.search(r"\*\*Tags\*\*: ([^\n]*)", txt)
        issues.append({"id": bf.stem, "title": txt.split("\n", 1)[0].lstrip("# ").strip(), "url": str(bf),
                       "tags": [t.strip().lower() for t in (m.group(1) if m else "").split(",")]})
    return issues


def report_issue(
    cfg: dict[str, Any],
    *,
    title: str,
    steps: list[str],
    actual: str,
    expected: str,
    severity: str,
    priority: int,
    tags: list[str],
    marker_tag: str | None,
    role: str | None,
    account: str | None,
    uc_id: str | None,
    screenshots: list[Path],
    system_info_extra: str,
    iteration_override: str | None,
    dry_run: bool,
    same_as: str | None = None,
) -> dict[str, Any]:
    provider = cfg["tracker"]["provider"]
    # The tester names the phone it used, but the tracker may be public and the serial number identifies someone's phone.
    if serial := (cfg.get("android") or {}).get("serial"):
        title, actual, expected, system_info_extra, *steps = (
            str(s or "").replace(serial, "(device id removed)") for s in (title, actual, expected, system_info_extra, *steps)
        )
    branch = git_out("branch", "--show-current")
    commit = git_out("rev-parse", "--short", "HEAD")
    clean_tags = list(dict.fromkeys(t.strip() for t in [*(cfg["tracker"].get("default_labels") or []), *tags] if t and t.strip()))
    shots_md = "".join(f"\n- `{sp.as_posix()}`" for sp in screenshots if sp)
    best_dup, ask = find_duplicate(title, open_qa_issues(cfg, (cfg["tracker"].get("default_labels") or [""])[0].strip()), marker_tag, same_as)
    if ask:
        return {
            "action": "undecided", "provider": provider, "title": title, "similar_open_bugs": [{k: i[k] for k in ("id", "title", "url")} for i in ask],
            "next": 'Nothing was filed yet. Would one fix close this and one of these bugs? Then set "same_as" to its id in the JSON file, '
                    'otherwise set "same_as" to "new". Then run bug-report again.',
        }

    # --- 1. GITHUB ISSUES ---
    if provider == "github":
        repo_args = ["--repo", cfg["tracker"]["github_repo"]] if cfg["tracker"].get("github_repo") else []
        if dry_run:
            return {"action": "would_comment" if best_dup else "would_create", "provider": "github", "duplicate": best_dup, "title": title, "tags": clean_tags}

        md_steps = "\n".join(f"{i}. {STEP_NUM_RE.sub('', s.strip())}" for i, s in enumerate(steps, 1))
        body_md = (
            f"**Context:** Branch `{branch}` @ `{commit}`"
            + (f" | Use Case: `{uc_id}`" if uc_id else "")
            + (f" | Role: `{role}` (`{account or '-'}`)" if role else "")
            + f" | Severity: `{severity}`\n\n"
            f"### Reproduction Steps\n{md_steps}\n\n"
            f"### Actual\n{actual}\n\n"
            f"### Expected\n{expected}\n"
            + (f"\n### Screenshots (tester's machine)\n{shots_md}\n" if shots_md else "")
            + (f"\n### System Info\n{system_info_extra}\n" if system_info_extra else "")
        )
        if best_dup:
            subprocess.run(["gh", "issue", "comment", best_dup["id"], *repo_args, "--body", f"**[QA-AI Re-confirmed]** {title}\n\n{body_md}"], check=True)
            return {"action": "commented", "provider": "github", "id": best_dup["id"], "url": best_dup["url"], "matched": best_dup}

        for lb in clean_tags:
            subprocess.run(["gh", "label", "create", lb, *repo_args, "--force"], capture_output=True)
        lbl_args = [arg for lb in clean_tags for arg in ("--label", lb)]
        cr = subprocess.run(["gh", "issue", "create", *repo_args, "--title", title, "--body", body_md, *lbl_args], capture_output=True, text=True, encoding="utf-8", errors="replace", check=True)
        url = cr.stdout.strip().splitlines()[-1]
        num = url.rstrip("/").rsplit("/", 1)[-1]
        return {"action": "created", "provider": "github", "id": num, "url": url}

    # --- 2. AZURE DEVOPS BOARDS ---
    if provider == "azure-devops":
        proj = cfg["tracker"]["azure_project"]
        area = cfg["tracker"].get("azure_area_path") or proj
        iteration = detect_ado_sprint(cfg, iteration_override)
        if dry_run:
            return {"action": "would_comment" if best_dup else "would_create", "provider": "azure-devops", "duplicate": best_dup, "iteration": iteration, "title": title}

        att_urls: list[tuple[str, str]] = []
        for sp in screenshots:
            if sp and sp.exists():
                aq = urllib.parse.urlencode({"fileName": sp.name, "api-version": "7.1"})
                up = ado_request(cfg, f"/_apis/wit/attachments?{aq}", method="POST", body=sp.read_bytes(), content_type="application/octet-stream")
                att_urls.append((sp.name, up["url"]))

        ol = "<ol>" + "".join(f"<li>{html.escape(STEP_NUM_RE.sub('', s.strip()))}</li>" for s in steps) + "</ol>"
        imgs_html = "".join(f'<div><p><b>{html.escape(n)}</b>:</p><img src="{u}" style="max-width:100%;" /></div>' for n, u in att_urls)
        repro_html = (
            f"<p>Branch: <code>{html.escape(branch)}@{html.escape(commit)}</code>"
            + (f" | UC: <code>{html.escape(uc_id)}</code>" if uc_id else "")
            + (f" | Role: <code>{html.escape(role)}</code>" if role else "")
            + f"</p><p><b>Reproduction steps:</b></p>{ol}"
            f"<p><b>Actual:</b><br/>{html.escape(actual).replace(chr(10), '<br/>')}</p>"
            f"<p><b>Expected:</b><br/>{html.escape(expected).replace(chr(10), '<br/>')}</p>{imgs_html}"
        )
        org = cfg["tracker"]["azure_org"].rstrip("/")
        if best_dup:
            wid = best_dup["id"]
            ops: list[dict[str, Any]] = [{"op": "add", "path": "/fields/System.History", "value": f"<p><b>[QA-AI Re-confirmed]</b> {html.escape(title)}</p>{repro_html}"}]
            for n, u in att_urls:
                ops.append({"op": "add", "path": "/relations/-", "value": {"rel": "AttachedFile", "url": u, "attributes": {"comment": n}}})
            ado_request(cfg, f"/_apis/wit/workitems/{wid}?api-version=7.1", method="PATCH", body=ops, content_type="application/json-patch+json")
            return {"action": "commented", "provider": "azure-devops", "id": wid, "url": best_dup["url"], "iteration": iteration}

        ops = [
            {"op": "add", "path": "/fields/System.Title", "value": title.strip()},
            {"op": "add", "path": "/fields/System.AreaPath", "value": area},
            {"op": "add", "path": "/fields/System.IterationPath", "value": iteration},
            {"op": "add", "path": "/fields/Microsoft.VSTS.Common.Severity", "value": severity},
            {"op": "add", "path": "/fields/Microsoft.VSTS.Common.Priority", "value": int(priority)},
            {"op": "add", "path": "/fields/System.Tags", "value": "; ".join(clean_tags)},
            {"op": "add", "path": "/fields/Microsoft.VSTS.TCM.ReproSteps", "value": repro_html},
            {"op": "add", "path": "/fields/Microsoft.VSTS.TCM.SystemInfo", "value": html.escape(system_info_extra)},
        ]
        for n, u in att_urls:
            ops.append({"op": "add", "path": "/relations/-", "value": {"rel": "AttachedFile", "url": u, "attributes": {"comment": n}}})
        cr = ado_request(cfg, "/_apis/wit/workitems/$Bug?api-version=7.1", method="POST", body=ops, content_type="application/json-patch+json")
        wid = str(cr["id"])
        return {"action": "created", "provider": "azure-devops", "id": wid, "url": f"{org}/{proj}/_workitems/edit/{wid}", "iteration": iteration}

    # --- 3. LOCAL MARKDOWN BUGS ---
    bugs_dir = REPO_ROOT / cfg["tracker"].get("local_bugs_dir", "qa/bugs")
    bugs_dir.mkdir(parents=True, exist_ok=True)
    if best_dup:
        if not dry_run:
            with open(best_dup["url"], "a", encoding="utf-8", newline="\n") as fh:
                fh.write(f"\n---\n**Re-confirmed ({now_iso()} @ `{commit}`):** {actual}\n")
        return {"action": "would_comment" if dry_run else "commented", "provider": "local", "id": best_dup["id"], "url": best_dup["url"]}

    # Next number after the highest existing one: counting files would reuse (and overwrite) an ID after a deletion.
    next_num = max((int(m.group(1)) for bf in bugs_dir.glob("BUG-*.md") if (m := re.fullmatch(r"BUG-(\d+)", bf.stem))), default=0) + 1
    bug_id = f"BUG-{next_num:04d}"
    target = bugs_dir / f"{bug_id}.md"
    if dry_run:
        return {"action": "would_create", "provider": "local", "id": bug_id, "url": str(target)}
    md_steps = "\n".join(f"{i}. {STEP_NUM_RE.sub('', s.strip())}" for i, s in enumerate(steps, 1))
    target.write_text(
        f"# {title}\n\n- **ID**: `{bug_id}` | **Severity**: `{severity}` | **Tags**: {', '.join(clean_tags)}\n"
        f"- **Role**: `{role or '-'}` (`{account or '-'}`) | **Use Case**: `{uc_id or '-'}` | **Commit**: `{branch}@{commit}`\n\n"
        f"## Reproduction Steps\n{md_steps}\n\n## Actual\n{actual}\n\n## Expected\n{expected}\n"
        + (f"\n## Screenshots\n{shots_md}\n" if shots_md else ""),
        encoding="utf-8",
        newline="\n",
    )
    return {"action": "created", "provider": "local", "id": bug_id, "url": str(target)}


# ---------------------------------------------------------------------------
# CLI Commands
# ---------------------------------------------------------------------------

def cmd_sync(_args: argparse.Namespace) -> None:
    print(json.dumps(sync_db(), indent=2))


def cmd_export_md(_args: argparse.Namespace) -> None:
    sync_db()
    print(json.dumps(export_markdown(), indent=2))


def cmd_roles(args: argparse.Namespace) -> None:
    roles = load_roles().get("roles", [])
    if args.role:
        roles = [r for r in roles if r["id"] == args.role]
    if args.format == "json":
        print(json.dumps(roles, indent=2, ensure_ascii=False))
        return
    for r in roles:
        print(f"{r['id']:24s} | acct={r.get('test_account', '-'):26s} | {r['title']}")


def cmd_upsert_uc(args: argparse.Namespace) -> None:
    raw = (Path(args.file).read_text(encoding="utf-8-sig") if args.file else sys.stdin.read()).strip()
    if not raw:
        raise RuntimeError("No input provided to upsert-uc")
    if raw.startswith("["):
        incoming = json.loads(raw)
    elif raw.startswith("{") and "\n{" not in raw:
        obj = json.loads(raw)
        incoming = obj["use_cases"] if isinstance(obj, dict) and "use_cases" in obj else [obj]
    else:
        incoming = [json.loads(ln) for ln in raw.splitlines() if ln.strip()]

    required = ("id", "chapter", "section_title", "role", "title", "steps", "expected_result")
    rmap = roles_by_id()
    existing_all = {r["id"]: r for r in load_all_jsonl()}
    ts = now_iso()

    for rec in incoming:
        missing = [k for k in required if not rec.get(k)]
        if missing:
            raise RuntimeError(f"Use case {rec.get('id', '?')} missing required fields: {missing}")
        ri = rmap.get(rec["role"], {})
        prev = existing_all.get(rec["id"], {})
        existing_all[str(rec["id"]).strip()] = {
            "id": str(rec["id"]).strip(),
            "chapter": str(rec["chapter"]).strip(),
            "doc_path": str(rec.get("doc_path") or rec.get("wiki_path") or prev.get("doc_path") or rec["chapter"]).strip(),
            "section_number": str(rec.get("section_number", prev.get("section_number", "1"))).strip(),
            "section_title": str(rec["section_title"]).strip(),
            "manual_pages": str(rec.get("manual_pages", prev.get("manual_pages", ""))).strip(),
            "role": str(rec["role"]).strip(),
            "role_title": str(rec.get("role_title") or ri.get("title") or rec["role"]).strip(),
            "test_account": str(rec.get("test_account") or ri.get("test_account") or "admin").strip(),
            "title": str(rec["title"]).strip(),
            "type": str(rec.get("type", "happy_path")).strip(),
            "priority": str(rec.get("priority", "P2")).strip(),
            "preconditions": rec.get("preconditions") if isinstance(rec.get("preconditions"), list) else ([str(rec["preconditions"])] if rec.get("preconditions") else []),
            "steps": rec["steps"] if isinstance(rec["steps"], list) else [str(rec["steps"])],
            "expected_result": str(rec["expected_result"]).strip(),
            "tags": rec.get("tags") if isinstance(rec.get("tags"), list) else [],
            "created_at": prev.get("created_at", ts),
            "updated_at": ts,
        }

    open_db().close()  # fail on a broken local DB before qa/usecases/ is touched
    write_all_jsonl(list(existing_all.values()))
    print(json.dumps({"upserted": len(incoming), "db": sync_db(), "md": export_markdown()}, indent=2))


def cmd_delete_uc(args: argparse.Namespace) -> None:
    """Remove use cases from qa/usecases/. Their test_runs stay, so a use case that comes back gets its history back."""
    if not (args.id or args.chapter):
        raise RuntimeError("Give --id and/or --chapter.")
    ids = {x.strip() for x in (args.id or "").split(",") if x.strip()}
    chapter = slugify(args.chapter) if args.chapter else None
    records = load_all_jsonl()
    keep = [r for r in records if r["id"] not in ids and slugify(r["chapter"]) != chapter]
    removed = sorted(r["id"] for r in records if r not in keep)
    open_db().close()
    write_all_jsonl(keep)
    print(json.dumps({"removed": removed, "db": sync_db(), "md": export_markdown()}, indent=2))


def cmd_mail_check(args: argparse.Namespace) -> None:
    """Exit 0 only if the app may send mail to this address: a safe domain, or a mail catcher is configured."""
    t = load_config()["testing"]
    at, domain = args.address.rpartition("@")[1:]
    domain = domain.strip().lower().rstrip(".") if at else ""  # "test" alone is no safe domain, it may be a user name
    safe = [d.lower().lstrip(".") for d in t.get("safe_email_domains", [])]
    ok = bool(t.get("mail_catcher")) or any(domain == d or domain.endswith("." + d) for d in safe)
    out = {"address": args.address, "domain": domain, "send_allowed": ok}
    if not (at or ok):
        out["note"] = ("No @, so this is no address. In a field for an e-mail address you may still submit it to see it refused: it reaches nobody. "
                       "If it is a user name, mail goes to that account's address: check that one.")
    print(json.dumps(out))
    sys.exit(0 if ok else 3)


def build_uc_filter(args: argparse.Namespace) -> tuple[str, list[Any]]:
    clauses: list[str] = []
    params: list[Any] = []
    if getattr(args, "id", None):
        ids = [x.strip() for x in args.id.split(",") if x.strip()]
        clauses.append(f"uc.id IN ({','.join('?' for _ in ids)})")
        params.extend(ids)
    if getattr(args, "role", None):
        clauses.append("(uc.role = ? OR LOWER(uc.role_title) LIKE ?)")
        params.extend([args.role, f"%{args.role.lower()}%"])
    if getattr(args, "chapter", None):
        clauses.append("LOWER(uc.chapter) LIKE ?")
        params.append(f"%{args.chapter.lower()}%")
    if getattr(args, "section", None):
        clauses.append("(LOWER(uc.section_title) LIKE ? OR uc.section_number LIKE ?)")
        params.extend([f"%{args.section.lower()}%", f"{args.section}%"])
    if getattr(args, "type", None):
        clauses.append("uc.type = ?")
        params.append(args.type)
    if getattr(args, "priority", None):
        clauses.append("uc.priority = ?")
        params.append(args.priority.upper())
    if getattr(args, "search", None):
        tokens = [re.sub(r'["\'()*:]', "", t) for t in args.search.split()]
        tokens = [t for t in tokens if t]
        if tokens:
            clauses.append("uc.id IN (SELECT id FROM use_cases_fts WHERE use_cases_fts MATCH ?)")
            params.append(" AND ".join(f'"{t}"*' for t in tokens))
    status = getattr(args, "status", None)
    stale_days = getattr(args, "stale_days", 7)
    if status == "untested":
        clauses.append("uc.last_tested IS NULL")
    elif status == "tested":
        clauses.append("uc.last_tested IS NOT NULL")
    elif status == "passed":
        clauses.append("uc.last_result = 'pass'")
    elif status == "failed":
        clauses.append("uc.last_result = 'fail'")
    elif status == "stale":
        cutoff = (dt.datetime.now(dt.timezone.utc).astimezone() - dt.timedelta(days=stale_days)).isoformat(timespec="seconds")
        clauses.append("(uc.last_tested IS NULL OR uc.last_tested < ?)")
        params.append(cutoff)
    if getattr(args, "where", None):
        clauses.append(f"({args.where})")
    return (("WHERE " + " AND ".join(clauses)) if clauses else ""), params


def cmd_query(args: argparse.Namespace) -> None:
    conn = open_db()
    sync_db(conn)
    where_sql, params = build_uc_filter(args)
    rows = [row_to_dict(r) for r in conn.execute(f"SELECT uc.* FROM use_cases uc {where_sql} ORDER BY uc.chapter, uc.section_number, uc.id LIMIT ?", [*params, args.limit]).fetchall()]
    conn.close()
    if args.format == "json":
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    if args.format == "md":
        for r in rows:
            print(f"### `{r['id']}` [{r['priority']}/{r['type']}] {r['title']}\n- Role: `{r['role']}` (`{r['test_account']}`) | Last tested: `{r['last_tested'] or 'never'}`")
            for idx, st in enumerate(r["steps"], 1):
                print(f"  {idx}. {st}")
            print(f"- Expected: {r['expected_result']}\n")
        return
    print(f"Found {len(rows)} use case(s):")
    for r in rows:
        print(f"{r['id']:14s} | {(r['last_tested'] or 'never')[:19]:19s} | {(r['last_result'] or '-')[:6]:6s} | {r['priority']:2s} | {r['type']:11s} | {r['role']:20s} | {r['chapter']} > {r['section_title']} :: {r['title']}")


def cmd_sql(args: argparse.Namespace) -> None:
    sync_db()
    # Opened read-only: a keyword check let "WITH x AS (SELECT 1) DELETE ..." through.
    conn = sqlite3.connect(f"{DB_PATH.as_uri()}?mode=ro", uri=True)  # as_uri escapes a "#" or "%" in the path
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(args.query.strip()).fetchall()]
    finally:
        conn.close()
    if args.format == "json":
        print(json.dumps(rows, indent=2, ensure_ascii=False))
        return
    if not rows:
        print("(0 rows)")
        return
    cols = list(rows[0].keys())
    widths = {c: max(len(c), *(min(60, len(str(r.get(c, "")))) for r in rows)) for c in cols}
    print(" | ".join(c.ljust(widths[c]) for c in cols))
    print("-+-".join("-" * widths[c] for c in cols))
    for r in rows:
        print(" | ".join(str(r.get(c, ""))[:60].ljust(widths[c]) for c in cols))


def cmd_stats(_args: argparse.Namespace) -> None:
    cfg = load_config()
    days = int(cfg["testing"].get("cooldown_days", 7))
    conn = open_db()
    sync_db(conn)
    cutoff = (dt.datetime.now(dt.timezone.utc).astimezone() - dt.timedelta(days=days)).isoformat(timespec="seconds")
    summary = dict(
        conn.execute(
            """
            SELECT COUNT(*) AS total,
                   SUM(CASE WHEN last_tested IS NULL THEN 1 ELSE 0 END) AS never_tested,
                   SUM(CASE WHEN last_tested IS NOT NULL AND last_tested >= ? THEN 1 ELSE 0 END) AS tested_recently,
                   SUM(CASE WHEN last_tested IS NULL OR last_tested < ? THEN 1 ELSE 0 END) AS eligible_now,
                   SUM(CASE WHEN last_result = 'pass' THEN 1 ELSE 0 END) AS last_pass,
                   SUM(CASE WHEN last_result = 'fail' THEN 1 ELSE 0 END) AS last_fail,
                   COUNT(DISTINCT chapter) AS chapters,
                   COUNT(DISTINCT section_title) AS sections,
                   COUNT(DISTINCT role) AS roles
            FROM use_cases
            """,
            (cutoff, cutoff),
        ).fetchone()
    )
    by_ch = [dict(r) for r in conn.execute("SELECT chapter, COUNT(*) AS total, SUM(last_tested IS NOT NULL) AS tested, SUM(last_result = 'fail') AS failed FROM use_cases GROUP BY chapter ORDER BY chapter").fetchall()]
    runs_cnt = conn.execute("SELECT COUNT(*) FROM test_runs").fetchone()[0]
    bugs_cnt = conn.execute("SELECT COUNT(*) FROM local_bugs").fetchone()[0]
    vulns_cnt = conn.execute("SELECT COUNT(*) FROM local_vulnerabilities").fetchone()[0]
    conn.close()
    print(json.dumps({"project": cfg["project_name"], "summary": summary, "local_runs": runs_cnt, "local_bugs": bugs_cnt, "local_vulnerabilities": vulns_cnt, "by_chapter": by_ch}, indent=2))


def cmd_pick(args: argparse.Namespace) -> None:
    cfg = load_config()
    count = args.count if args.count is not None else int(cfg["testing"].get("default_count", 5))
    days = args.days if args.days is not None else int(cfg["testing"].get("cooldown_days", 7))
    conn = open_db()
    sync_db(conn)
    where_sql, params = build_uc_filter(args)
    if not args.id and days > 0:
        cutoff = (dt.datetime.now(dt.timezone.utc).astimezone() - dt.timedelta(days=days)).isoformat(timespec="seconds")
        # A blocked run never exercised the use case (stack down, no browser...), so it doesn't start the cooldown.
        cond = "(uc.last_tested IS NULL OR uc.last_tested < ? OR uc.last_result = 'blocked')"
        where_sql = f"{where_sql} AND {cond}" if where_sql else f"WHERE {cond}"
        params.append(cutoff)

    candidates = [row_to_dict(r) for r in conn.execute(f"SELECT uc.* FROM use_cases uc {where_sql}", params).fetchall()]
    conn.close()
    rng = random.Random(args.seed) if args.seed is not None else random.SystemRandom()
    picked = candidates if len(candidates) <= count else rng.sample(candidates, count)

    roles_data = load_roles()
    default_pw = roles_data.get("default_password", "changeme")
    rmap = {r["id"]: r for r in roles_data.get("roles", [])}
    for uc in picked:
        ri = rmap.get(uc["role"], {})
        uc["role_details"] = {
            "persona": ri.get("persona", ""),
            "username": uc.get("test_account") or ri.get("test_account", ""),
            "password": ri.get("password") or default_pw,
            "alternate_accounts": ri.get("alternate_accounts", []),
            "allowed": ri.get("allowed", []),
            "forbidden": ri.get("forbidden", []),
        }
    run_ts = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    (LOCAL_DIR / "runs" / run_ts).mkdir(parents=True, exist_ok=True)  # so the agent never needs a shell mkdir
    print(json.dumps({"base_url": cfg["app"]["base_url"], "run_ts": run_ts, "evidence_dir": f"qa/local/runs/{run_ts}", "eligible_pool_size": len(candidates), "cooldown_days": days, "picked_count": len(picked), "use_cases": picked}, indent=2, ensure_ascii=False))


def cmd_record_run(args: argparse.Namespace) -> None:
    conn = open_db()
    sync_db(conn)
    uc = conn.execute("SELECT * FROM use_cases WHERE id = ?", (args.uc_id,)).fetchone()
    if not uc:
        conn.close()
        raise RuntimeError(f"Unknown use case ID: {args.uc_id}")
    ts = args.tested_at or now_iso()
    res = args.result.lower()
    branch = git_out("branch", "--show-current")
    commit = git_out("rev-parse", "--short", "HEAD")
    tester = getpass.getuser()
    cur = conn.execute(
        """
        INSERT INTO test_runs (
            uc_id, tested_at, result, role, account, duration_sec, notes,
            screenshots, bug_ids, doc_updates, git_branch, git_commit, tester
        ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            args.uc_id, ts, res, uc["role"], args.account or uc["test_account"], args.duration,
            args.notes or "", json.dumps(args.screenshot or []), json.dumps(args.bug_id or []),
            json.dumps(args.doc_updated or []), branch, commit, tester,
        ),
    )
    conn.execute(
        """
        UPDATE use_cases SET
            last_tested = ?, last_result = ?, last_run_by = ?, last_notes = ?,
            run_count = run_count + 1,
            fail_count = fail_count + CASE WHEN ? = 'fail' THEN 1 ELSE 0 END
        WHERE id = ?
        """,
        (ts, res, tester, args.notes or "", res, args.uc_id),
    )
    conn.commit()
    export_local_status(conn)
    conn.close()
    print(json.dumps({"run_id": cur.lastrowid, "uc_id": args.uc_id, "tested_at": ts, "result": res}, indent=2))


def cmd_bug_report(args: argparse.Namespace) -> None:
    cfg = load_config()
    payload = read_json(args.json_file) if args.json_file else {}
    title = args.title or payload.get("title")
    steps = args.step or payload.get("steps") or []
    if isinstance(steps, str):
        steps = [s.strip() for s in steps.splitlines() if s.strip()]
    actual = args.actual or payload.get("actual", "")
    expected = args.expected or payload.get("expected", "")
    if not (title and steps and actual and expected):
        raise RuntimeError("bug-report requires title, steps, actual, and expected.")
    uc_id = args.uc_id or payload.get("uc_id")
    role = args.role or payload.get("role")
    account = args.account or payload.get("account")
    severity = map_vuln_severity(args.severity or payload.get("severity", ""))[0]  # trackers reject any other spelling
    priority = int(str(args.priority or payload.get("priority") or 2).upper().lstrip("P"))
    shots_raw = args.screenshot or payload.get("screenshots") or ([payload["screenshot"]] if payload.get("screenshot") else [])
    shots = [Path(s) for s in shots_raw if s]

    marker = f"uc:{uc_id}" if uc_id else None
    tags = [t for t in [role, marker, *(payload.get("tags") or [])] if t]
    res = report_issue(
        cfg, title=title, steps=steps, actual=actual, expected=expected, severity=severity,
        priority=priority, tags=tags, marker_tag=marker, role=role, account=account, uc_id=uc_id,
        screenshots=shots, system_info_extra=args.system_info or payload.get("system_info", ""),
        iteration_override=args.iteration, dry_run=args.dry_run, same_as=str(args.same_as or payload.get("same_as") or "") or None,
    )
    if res["action"] == "undecided":
        print(json.dumps(res, indent=2, ensure_ascii=False))
        raise SystemExit(2)  # not 0: a caller that ignores the output must not take the bug for filed
    if not args.dry_run:
        conn = open_db()
        conn.execute(
            """
            INSERT INTO local_bugs (
                external_id, tracker_action, external_url, uc_id, role, title,
                severity, priority, iteration, repro_steps, expected, actual, screenshot_path, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(res.get("id", "")), res["action"], res.get("url"), uc_id, role, title,
                severity, priority, res.get("iteration", ""), json.dumps(steps, ensure_ascii=False),
                expected, actual, str(shots[0]) if shots else None, now_iso(),
            ),
        )
        conn.commit()
        conn.close()
    print(json.dumps(res, indent=2, ensure_ascii=False))


def map_vuln_severity(sev_str: str) -> tuple[str, int]:
    s = str(sev_str).lower()
    if "crit" in s:
        return "1 - Critical", 1
    if "high" in s:
        return "2 - High", 1
    if "low" in s or "info" in s:
        return "4 - Low", 3
    return "3 - Medium", 2


# ---------------------------------------------------------------------------
# Regression tests from passing runs
# ---------------------------------------------------------------------------
# The agent never writes JavaScript: it describes what it did as JSON steps, and this renders them through a fixed
# template with every value JSON-quoted. A test file the agent wrote itself would be code it then gets to run.
TEST_ACTIONS = {
    "goto": "value", "click": "target", "dblclick": "target", "hover": "target", "check": "target", "uncheck": "target",
    "fill": "both", "type": "both", "select": "both", "press": "value",
    "expect_visible": "target", "expect_hidden": "target", "expect_text": "both", "expect_value": "both",
    "expect_count": "both", "expect_url": "value",
}
TEST_TARGETS = ("testid", "role", "text", "label", "placeholder")


def js(v: Any) -> str:
    return json.dumps(v, ensure_ascii=False)


def render_locator(t: Any) -> str:
    if not isinstance(t, dict) or sum(k in t for k in TEST_TARGETS) != 1 or set(t) - {*TEST_TARGETS, "name", "exact", "nth"}:
        raise RuntimeError(f"target needs exactly one of {', '.join(TEST_TARGETS)} (plus optional name, exact, nth): {t}")
    exact = {"exact": True} if t.get("exact") else {}
    if "role" in t:
        if not re.fullmatch(r"[a-z]+", str(t["role"])):
            raise RuntimeError(f"not an ARIA role: {t['role']}")
        opts = {**({"name": str(t["name"])} if "name" in t else {}), **exact}
        loc = f"page.getByRole({js(t['role'])}{', ' + js(opts) if opts else ''})"
    else:
        kind = next(k for k in TEST_TARGETS if k in t)
        fn = {"testid": "getByTestId", "text": "getByText", "label": "getByLabel", "placeholder": "getByPlaceholder"}[kind]
        loc = f"page.{fn}({js(str(t[kind]))}{', ' + js(exact) if exact and kind != 'testid' else ''})"
    if "nth" in t:
        loc += ".last()" if int(t["nth"]) == -1 else f".nth({int(t['nth'])})"
    return loc


def render_step(st: Any) -> str:
    if not isinstance(st, dict) or st.get("do") not in TEST_ACTIONS:
        raise RuntimeError(f"each step needs \"do\": one of {', '.join(TEST_ACTIONS)}: {st}")
    do, need = st["do"], TEST_ACTIONS[st["do"]]
    if need in ("target", "both") and "target" not in st:
        raise RuntimeError(f"{do} needs a target: {st}")
    if need in ("value", "both") and "value" not in st:
        raise RuntimeError(f"{do} needs a value: {st}")
    loc = render_locator(st["target"]) if "target" in st else ""
    val = st.get("value")
    if do == "goto":
        return f"await page.goto({js(str(val))});"
    if do == "press":
        return f"await {loc}.press({js(str(val))});" if loc else f"await page.keyboard.press({js(str(val))});"
    if do == "expect_url":
        return f"await expect(page).toHaveURL(new RegExp({js(re.escape(str(val)))}));"
    if do == "expect_count":
        return f"await expect({loc}).toHaveCount({int(val)});"
    return {
        "click": f"await {loc}.click();", "dblclick": f"await {loc}.dblclick();", "hover": f"await {loc}.hover();",
        "check": f"await {loc}.check();", "uncheck": f"await {loc}.uncheck();",
        "fill": f"await {loc}.fill({js(str(val))});", "type": f"await {loc}.pressSequentially({js(str(val))});",
        "select": f"await {loc}.selectOption({js(str(val))});",
        "expect_visible": f"await expect({loc}).toBeVisible();", "expect_hidden": f"await expect({loc}).toBeHidden();",
        "expect_text": f"await expect({loc}).toContainText({js(str(val))});",
        "expect_value": f"await expect({loc}).toHaveValue({js(str(val))});",
    }[do]


def render_test(gt: dict[str, Any], spec: dict[str, Any], uc: Any) -> str:
    steps = spec.get("steps") or []
    if not any(str(st.get("do", "")).startswith("expect_") for st in steps if isinstance(st, dict)):
        raise RuntimeError("add at least one expect_* step: without a check the test only proves the clicks did not crash")
    account = str(spec.get("account") or "")
    if account and not re.fullmatch(r"[A-Za-z0-9_.@+-]+", account):
        raise RuntimeError(f"unsafe account name: {account}")
    start = str(spec.get("start_path") or "/")
    login = (gt.get("login") or "").replace("{path}", js(start)).replace("{username}", js(account) if account else "undefined")
    body = [login or f"await page.goto({js(start)});", *(render_step(st) for st in steps)]
    title = f"{uc['id']}: {uc['title']}"
    return "\n".join([
        f"// Generated by Persona-QA from a passing run of {uc['id']} ({uc['role']}, {account or 'no sign-in'}) on {dt.date.today()}.",
        "// A later passing run of the same use case replaces this file: move it out of this folder before editing it.",
        *(gt.get("imports") or ["import { test, expect } from '@playwright/test';"]),
        "",
        f"test({js(title)}, async ({{ page }}) => {{",
        *(f"  {line}" for line in body),
        "});",
        "",
    ])


def cmd_save_test(args: argparse.Namespace) -> None:
    gt = (load_config().get("testing") or {}).get("generated_tests") or {}
    if not gt.get("dir"):
        print(json.dumps({"status": "off", "hint": "set testing.generated_tests.dir in qa/qa.config.json"}, indent=2))
        return
    spec = read_json(args.json_file)
    uc_id = str(spec.get("uc_id") or "")
    if not re.fullmatch(r"[A-Za-z0-9-]+", uc_id):
        raise RuntimeError(f"bad uc_id: {uc_id!r}")
    conn = open_db()
    sync_db(conn)
    uc = conn.execute("SELECT * FROM use_cases WHERE id = ?", (uc_id,)).fetchone()
    conn.close()
    if not uc or uc["last_result"] != "pass":
        raise RuntimeError(f"{uc_id} has no passing run recorded: run record-run --result pass first")
    source = render_test(gt, spec, uc)

    cwd = path_inside(REPO_ROOT, gt.get("run_cwd") or ".")
    target = path_inside(REPO_ROOT, f"{gt['dir'].rstrip('/')}/{uc_id.lower()}.spec.js")
    previous = target.read_bytes() if target.exists() else None
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_text(source, encoding="utf-8", newline="\n")
    rel = os.path.relpath(target, cwd).replace("\\", "/")
    try:
        res = subprocess.run(f"{gt.get('run_command') or 'npx playwright test'} {rel}", cwd=cwd, shell=True, capture_output=True,
                             text=True, encoding="utf-8", errors="replace", timeout=int(gt.get("timeout_sec") or 600))
        ok, out = res.returncode == 0, (res.stdout or "") + (res.stderr or "")
    except subprocess.TimeoutExpired:
        ok, out = False, "timed out"
    if ok:
        print(json.dumps({"status": "saved", "file": target.relative_to(REPO_ROOT.resolve()).as_posix()}, indent=2))
        return
    # A failing draft never stays in the test folder; the test an earlier run saved comes back. The steps JSON is the
    # record: save-test on it again renders the same file.
    if previous is None:
        target.unlink()
    else:
        target.write_bytes(previous)
    print(json.dumps({"status": "failed", "output_tail": out[-3000:]}, indent=2))



def cmd_audit_init(_args: argparse.Namespace) -> None:
    """Create the audit folder with its own copy of the security-audit skill (Claude Code never pre-approves `cp -r`)."""
    ts = dt.datetime.now().strftime("%Y-%m-%d_%H%M%S")
    out = QA_DIR / "security" / ts
    shutil.copytree(REPO_ROOT / ".claude" / "skills" / "security-audit", out / "skill")
    (out / "results").mkdir()
    print(json.dumps({"ts": ts, "out": f"qa/security/{ts}"}, indent=2))


def github_visibility(cfg: dict[str, Any]) -> str:
    """PUBLIC, PRIVATE or INTERNAL; "" when gh cannot tell."""
    repo = [cfg["tracker"]["github_repo"]] if cfg["tracker"].get("github_repo") else []
    res = subprocess.run(["gh", "repo", "view", *repo, "--json", "visibility", "--jq", ".visibility"], cwd=REPO_ROOT, capture_output=True, text=True, encoding="utf-8", errors="replace")
    return res.stdout.strip().upper() if res.returncode == 0 else ""


def cmd_vuln_report(args: argparse.Namespace) -> None:
    cfg = load_config()
    if cfg["tracker"]["provider"] == "github" and not args.dry_run and not cfg["security_audit"].get("allow_public_issues"):
        visibility = github_visibility(cfg)
        if visibility not in ("PRIVATE", "INTERNAL"):
            raise RuntimeError(
                f"Nothing was published: the GitHub repository is {visibility.lower() or 'of unknown visibility'}, and an issue would tell everyone how to "
                f"attack the app. The findings stay in {args.audit_dir or 'qa/security'}; do not file them another way. To publish them "
                "anyway, set security_audit.allow_public_issues to true in qa/qa.config.json."
            )
    if args.findings_file:
        raw = read_json(args.findings_file)
        findings = raw if isinstance(raw, list) else (raw.get("findings") or raw.get("vulnerabilities") or [raw])
    else:
        if not args.title:
            raise RuntimeError("Provide --findings-file or --title.")
        findings = [{"title": args.title, "severity": args.severity, "category": args.category, "file": args.file_path or "", "line": args.lines or "", "summary": args.summary or "", "fix": args.remediation or ""}]

    results, unclear = [], []
    conn = open_db()
    for f in findings:
        check_obj = f.get("check") or f.get("secondCheck") or f.get("second_check") or {}
        check_verdict = str(check_obj.get("verdict", "") if isinstance(check_obj, dict) else "").lower()
        status_val = str(f.get("status", f.get("verdict", check_verdict or "confirmed"))).lower()
        if f.get("false_positive") is True or status_val in ("rejected", "false_positive", "disproven", "invalid", "refuted", "not_security", "not-security", "primitive") or check_verdict in ("refuted", "not_security", "not-security", "primitive", "false_positive"):
            continue

        title = f.get("title") or f.get("name") or "Security vulnerability"
        sev_raw = (check_obj.get("severity") if isinstance(check_obj, dict) and check_obj.get("severity") else None) or f.get("severity") or "Medium"
        ado_sev, ado_prio = map_vuln_severity(sev_raw)
        cat = f.get("category") or f.get("attack_class") or f.get("cwe") or "security"
        cwe = f.get("cwe") or ""
        fpath = f.get("file") or f.get("file_path") or f.get("location") or ""
        lines = str(f.get("lines") or f.get("line_range") or f.get("line") or "")
        loc = f"{fpath}:{lines}" if (fpath and lines) else (fpath or "repository")
        if "unclear" in (status_val, check_verdict) or status_val == "needs_validation":
            unclear.append({"title": title, "location": loc, "severity": sev_raw})  # not confirmed: for a person to decide
            continue
        # Hashed, not cut to the tracker's label length: a long path left no room for the category and the title, so
        # every finding in one file got the same key and only the first was filed.
        fkey = "sec:" + "-".join(hashlib.sha256(s.lower().encode("utf-8")).hexdigest()[:8] for s in (str(fpath), f"{cat}\n{title}"))

        parts = [p for p in [
            f"Attacker/Input: {f['attacker']}" if f.get("attacker") else "",
            f"Missing control: {f['missing_control']}" if f.get("missing_control") else "",
            f"Impact: {f.get('impact') or f.get('summary') or f.get('description')}" if (f.get("impact") or f.get("summary") or f.get("description")) else "",
            f"Holds if: {f['holds_if']}" if f.get("holds_if") else "",
        ] if p]
        summary = " | ".join(parts) or title
        repro = f.get("path") or f.get("reproduction") or f"Inspect {loc}"
        remed = f.get("fix") or f.get("remediation") or "Apply input validation / authorization checks."
        steps = [f"Locate code at {loc}", *([f"Attacker: {f['attacker']}"] if f.get("attacker") else []), *(repro if isinstance(repro, list) else [f"Path: {repro}"])]

        res = report_issue(
            cfg, title=title, steps=steps, actual=f"[{sev_raw} | {cat}] {summary}",
            expected=f"Fix: {remed}", severity=ado_sev, priority=ado_prio,
            tags=["security", slugify(str(cat))[:30], *([slugify(cwe)] if cwe else []), fkey],
            marker_tag=fkey, role=None, account=None, uc_id=None, screenshots=[],
            system_info_extra=f"Audit dir: {args.audit_dir or 'qa/security'}\nLocation: {loc}",
            iteration_override=args.iteration, dry_run=args.dry_run,
        )
        if not args.dry_run:
            conn.execute(
                """
                INSERT INTO local_vulnerabilities (
                    audit_dir, finding_key, external_id, tracker_action, external_url,
                    title, severity, category, file_path, line_range, summary, remediation, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (args.audit_dir or "", fkey, str(res.get("id", "")), res["action"], res.get("url"), title, ado_sev, str(cat), fpath, lines, summary, remed, now_iso()),
            )
            conn.commit()
        results.append({"title": title, "location": loc, **res})
    conn.close()
    print(json.dumps({"published_count": len(results), "results": results, "unclear_not_published": unclear}, indent=2, ensure_ascii=False))


def http_ready(url: str, timeout: float = 5.0) -> bool:
    # Ask like a browser: Vite's dev server answers 404 to requests without an HTML Accept header,
    # so a bare urllib probe never saw a running frontend as up.
    req = urllib.request.Request(url, headers={"Accept": "text/html,*/*", "User-Agent": "persona-qa"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:
            return resp.status < 500
    except urllib.error.HTTPError as exc:
        return exc.code < 500  # the server answered; a 4xx is the app talking, not the app being down
    except Exception:
        return False


def port_open(url: str) -> bool:
    u = urllib.parse.urlsplit(url)
    try:
        with socket.create_connection((u.hostname or "localhost", u.port or (443 if u.scheme == "https" else 80)), timeout=3):
            return True
    except OSError:
        return False


def ensure_docker_daemon(timeout_sec: int = 180) -> None:
    if subprocess.run(["docker", "info"], capture_output=True).returncode == 0:
        return
    launched = False
    if sys.platform == "win32":
        for exe in (Path(r"C:\Program Files\Docker\Docker\Docker Desktop.exe"), Path(os.environ.get("ProgramFiles", r"C:\Program Files")) / "Docker" / "Docker" / "Docker Desktop.exe"):
            if exe.exists():
                subprocess.Popen([str(exe)], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                launched = True
                break
    elif sys.platform == "darwin" and Path("/Applications/Docker.app").exists():
        subprocess.Popen(["open", "-a", "Docker"], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        launched = True
    else:
        for cmd in (["systemctl", "--user", "start", "docker-desktop"], ["sudo", "-n", "systemctl", "start", "docker"]):
            if shutil.which(cmd[0]):
                subprocess.run(cmd, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                launched = True
    if not launched:
        raise RuntimeError("Docker daemon is not running and could not be auto-started.")
    deadline = time.time() + timeout_sec
    while time.time() < deadline:
        time.sleep(4)
        if subprocess.run(["docker", "info"], capture_output=True).returncode == 0:
            return
    raise RuntimeError(f"Docker daemon did not become ready within {timeout_sec}s.")


def cmd_stack_ensure(args: argparse.Namespace) -> None:
    cfg = load_config()
    app = cfg["app"]
    t0 = time.time()
    urls = [u for u in app.get("healthcheck_urls") or [app["base_url"]] if u]  # none: an Android app without a server
    if not args.reset_db and all(http_ready(u) for u in urls):
        print(json.dumps({"status": "already_up", "urls": urls, "elapsed_sec": round(time.time() - t0, 1)}, indent=2))
        return
    # Every health URL already accepts connections: the stack is running but still warming up (a first
    # request can take minutes). Starting it again would, from a git worktree, spin up a second compose
    # project (named after the worktree folder) fighting the running one for the same ports. Just wait.
    warming_up = not args.reset_db and all(port_open(u) for u in urls)
    if app.get("auto_start_docker", True) and not warming_up:
        ensure_docker_daemon()
    start_cmd = app.get("reset_command") if args.reset_db and app.get("reset_command") else app.get("start_command", "")
    timeout = args.timeout or int(app.get("startup_timeout_sec", 300))
    log_path = LOCAL_DIR / "stack.log"
    proc = None
    if start_cmd and not warming_up:
        # In the background: a dev server ("npm run dev") never exits, so waiting for it hung the run for good.
        LOCAL_DIR.mkdir(parents=True, exist_ok=True)
        with log_path.open("wb") as log:
            proc = subprocess.Popen(start_cmd, cwd=REPO_ROOT, shell=True, stdin=subprocess.DEVNULL, stdout=log, stderr=subprocess.STDOUT,
                                    start_new_session=True, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    running = proc is not None
    deadline = time.time() + timeout
    while time.time() < deadline:
        if running and proc.poll() is not None:
            if proc.returncode != 0:
                raise RuntimeError(f"App start command failed (exit {proc.returncode}): {log_path.read_text(encoding='utf-8', errors='replace')[-2000:]}")
            running, deadline = False, time.time() + timeout  # `docker compose up -d` is done; now the app gets its time to warm up
        # A reset has to finish first: until then the old stack still answers.
        if not (running and args.reset_db) and all(http_ready(u) for u in urls):
            print(json.dumps({"status": "ready", "urls": urls, "elapsed_sec": round(time.time() - t0, 1)}, indent=2))
            return
        time.sleep(1)
    still = f" `{start_cmd}` is still running (pid {proc.pid}, output in {log_path}); raise app.startup_timeout_sec if it needs longer." if running else ""
    raise RuntimeError(f"App healthchecks {urls} did not become ready within {timeout}s.{still}")


def cmd_install_claude_settings(_args: argparse.Namespace) -> None:
    """Merge CLAUDE_ALLOW, CLAUDE_DENY and the playwright MCP server into .claude/settings.json and .mcp.json (idempotent)."""
    path = REPO_ROOT / ".claude" / "settings.json"
    data = read_json(path) if path.exists() else {}
    perms = data.setdefault("permissions", {})
    perms["allow"] = list(dict.fromkeys([*(r for r in perms.get("allow", []) if r not in RETIRED_ALLOW), *CLAUDE_ALLOW]))
    perms["deny"] = list(dict.fromkeys([*perms.get("deny", []), *CLAUDE_DENY]))
    servers = data.setdefault("enabledMcpjsonServers", [])
    if "playwright" not in servers:
        servers.append("playwright")
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8", newline="\n")

    mcp_path = REPO_ROOT / ".mcp.json"
    mcp = read_json(mcp_path) if mcp_path.exists() else {}
    ours = {"command": "node", "args": ["qa/mcp-playwright.cjs"]}
    server = mcp.setdefault("mcpServers", {}).setdefault("playwright", ours)
    if server is ours:
        mcp_path.write_text(json.dumps(mcp, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    elif not any(str(a).endswith("mcp-playwright.cjs") for a in server.get("args", [])):
        print("[QA] WARNING: .mcp.json has its own 'playwright' server, so QA runs use that one, without the limits set in "
              "qa/mcp-playwright.cjs. Rename it to let Persona-QA add its own.", file=sys.stderr)
    print(json.dumps({"settings": str(path), "allow": perms["allow"], "deny": perms["deny"]}, indent=2))


def cmd_role_ensure(args: argparse.Namespace) -> None:
    cfg = load_config()
    roles_data = load_roles()
    default_pw = roles_data.get("default_password", "changeme")
    rmap = {r["id"]: r for r in roles_data.get("roles", [])}
    if args.role not in rmap:
        raise RuntimeError(f"Role '{args.role}' not found in qa/roles.json")
    role = rmap[args.role]
    username = args.account or role.get("test_account", "")
    pw = role.get("password") or default_pw
    prov = (cfg["app"].get("login") or {}).get("provision_command", "")
    if prov:
        for key, val in (("role", args.role), ("username", username), ("password", pw)):
            if f"{{{key}}}" in prov and not re.fullmatch(r"[A-Za-z0-9_.@+-]+", val):
                raise RuntimeError(f"{key} {val!r} has characters unsafe to put in provision_command (a shell command).")
        rendered = prov.replace("{role}", args.role).replace("{username}", username).replace("{password}", pw)
        res = subprocess.run(rendered, cwd=REPO_ROOT, shell=True, capture_output=True, text=True, encoding="utf-8", errors="replace")
        if res.returncode != 0:
            raise RuntimeError(f"role-ensure provision_command failed: {res.stderr}")
    print(json.dumps({"status": "ready", "role": args.role, "username": username, "password": pw}, indent=2))


# ---------------------------------------------------------------------------
# Android: one device, through adb
# ---------------------------------------------------------------------------
# Every command names the configured device and, except android-launch, acts only while the configured app has the input
# focus, so a run never touches another phone, another app, the lock screen or a permission dialog.
ANDROID_KEYS = ("BACK", "ENTER", "TAB", "DEL")  # not HOME, it leaves the app; not POWER, WAKEUP or MENU, they can unlock


def android_config() -> tuple[str, str]:
    cfg = load_config()["android"]
    if not (cfg.get("serial") and cfg.get("package")):
        raise RuntimeError("Set android.serial (the device's id in `adb devices`) and android.package in qa/qa.config.json.")
    return cfg["serial"], cfg["package"]


def adb(mode: str, command: str) -> bytes:
    """Run a command on the device and return what it printed, errors included. Mode: "shell", or "exec-out" for raw bytes."""
    serial, _ = android_config()
    exe = shutil.which("adb")
    if not exe:
        raise RuntimeError("adb is not on PATH. It comes with the Android SDK Platform-Tools.")
    try:
        res = subprocess.run([exe, "-s", serial, mode, command], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, timeout=60)
    except subprocess.TimeoutExpired:
        raise RuntimeError(f"{serial} did not answer within 60 s.") from None
    if res.returncode != 0:
        raise RuntimeError(res.stdout.decode("utf-8", "replace").strip()[:500] or f"adb failed with exit code {res.returncode}")
    return res.stdout


def adb_shell(command: str) -> str:
    out = adb("shell", command).decode("utf-8", "replace")
    if errors := re.findall(r"^Error.*", out, re.M):  # `am`, and `input` before Android 12, exit 0 after an error
        raise RuntimeError(" ".join(errors))
    return out


def android_focus() -> tuple[str, str]:
    """(package, description) of the window that gets the input; ("", ...) when no window does.

    The window's owner counts, not its title: a menu of the app is called "PopupWindow:1f2e". Not plain `dumpsys window`:
    that starts with the windows of the last ANR, which can be two hours old.
    """
    _, pkg = android_config()
    for _ in range(5):
        out = adb_shell("dumpsys window displays; dumpsys window windows")
        owners = dict(re.findall(r"Window #\d+ Window\{(\w+) .*?\bpackage=(\S+)", out, re.S))
        focused = [(owners.get(win, "?"), title) for win, title in re.findall(r"mCurrentFocus=Window\{(\w+) \S+ ([^\n}]*)", out)]
        if focused:  # one per display
            owner, title = next((w for w in focused if w[0] != pkg), focused[0])
            return owner, f"{title} ({owner})"
        time.sleep(0.5)  # no window has it for a moment while the app opens its next screen
    return "", "no window (is the screen off?)"


def android_guard() -> None:
    _, pkg = android_config()
    owner, front = android_focus()
    if owner != pkg:
        raise RuntimeError(f"{pkg} is not in front. In front: {front}")


def android_keyboard() -> tuple[list[list[int]] | None, str]:
    """(boxes, description) of the open on-screen keyboard; [] when it covers nothing, None when the device does not say where it is.

    Its window can be as large as the screen. "touchable region" is the part of it that Android sends touches to.
    """
    if "mInputShown=true" not in adb_shell("dumpsys input_method"):
        return [], ""
    windows = re.split(r"Window #\d+ ", adb_shell("dumpsys window windows"))
    regions = re.findall(r"touchable region=SkRegion\((.*)\)", "".join(w for w in windows if re.match(r"Window\{\w+ \S+ InputMethod\}", w)))
    if not regions:
        return None, "The keyboard is open, but this device does not say where. `android-key BACK` closes it."
    boxes = [[int(v) for v in box.split(",")] for box in re.findall(r"\(([-\d,]+)\)", "".join(regions))]
    where = " and ".join("[{},{}][{},{}]".format(*box) for box in boxes)
    return boxes, f"The keyboard is open and covers {where}. `android-key BACK` closes it." if boxes else ""


def android_input(command: str, start: tuple[int, int] | None = None) -> None:
    """Send input to the app. `start`: where a tap or swipe begins; one that begins on the keyboard would type something."""
    android_guard()
    if start:
        x, y = start
        boxes, keyboard = android_keyboard()
        if boxes is None or any(x1 <= x < x2 and y1 <= y < y2 for x1, y1, x2, y2 in boxes):
            raise RuntimeError(f"Nothing was sent: {x},{y} {'is' if boxes else 'may be'} on the keyboard. {keyboard}")
    adb_shell(f"input {command}")


def android_box(n: ET.Element) -> list[int]:
    return [int(v) for v in re.findall(r"-?\d+", n.get("bounds", ""))]


def android_labels(n: ET.Element) -> list[str]:
    return list(dict.fromkeys(v for k in ("text", "content-desc") if (v := " ".join(n.get(k, "").split()))))


def android_id(n: ET.Element) -> str:
    return n.get("resource-id", "").split(":id/")[-1]


def android_nodes() -> list[ET.Element]:
    """The app's elements on the screen, in document order: the window itself comes first."""
    android_guard()
    _, pkg = android_config()
    for _ in range(3):
        out = adb("exec-out", "uiautomator dump /dev/tty").decode("utf-8", "replace")
        try:
            tree = ET.fromstring(out[out.index("<hierarchy"):out.rindex(">") + 1])
        except (ValueError, ET.ParseError):  # "ERROR: could not get idle state.": something on the screen keeps moving
            tree = ET.Element("hierarchy")
        # An element that is scrolled out of view has an empty or inverted box: a tap on its middle would hit something else.
        nodes = [n for n in tree.iter("node") if n.get("package") == pkg and (b := android_box(n))[0] < b[2] and b[1] < b[3]]
        if nodes:
            return nodes
        time.sleep(1)
    raise RuntimeError(f"The app's screen cannot be read: {re.sub('<.*>', '', out, flags=re.S).strip()[:300]}")


def android_line(n: ET.Element) -> str:
    labels = [js(v) for v in android_labels(n)]
    if n.get("text", "").strip() and n.get("text") == n.get("hint"):  # Android 16 or later; an empty field gives its hint as its text
        labels[0] += " (maybe only example text)"
    state = [k for k in ("clickable", "scrollable", "selected", "focused") if n.get(k) == "true"]
    if n.get("checkable") == "true":
        state.append("checked" if n.get("checked") == "true" else "unchecked")
    if n.get("enabled") == "false":
        state.append("disabled")
    return " ".join([n.get("bounds", ""), n.get("class", "").split(".")[-1], *labels, *([f"#{android_id(n)}"] if android_id(n) else []), *state])


def android_show(nodes: list[ET.Element]) -> None:
    """Print the window, everything with a text, label or id, and what can be pressed although nothing in it has a name."""
    named = {n for n in nodes if android_labels(n) or android_id(n)}
    for n in nodes:
        if n is nodes[0] or n in named or (n.get("clickable") == "true" and named.isdisjoint(n.iter())):
            print(android_line(n))
    if keyboard := android_keyboard()[1]:
        print(keyboard)


def cmd_android_launch(args: argparse.Namespace) -> None:
    """Restart the app, so that every use case starts from the same screen, and print that screen."""
    serial, pkg = android_config()
    # ponytail: the first icon if the app has several (a debug tool may add one); a config key if that is the wrong one
    icon = re.search(rf"^\s*({re.escape(pkg)}/\S+)", adb_shell(f"cmd package query-activities --brief {shlex.quote(pkg)}"), re.M)
    if not icon:
        raise RuntimeError(f"{pkg} is not installed on {serial}, or it has no launcher icon.")
    owner, front = android_focus()
    if owner in ("", "com.android.systemui"):
        raise RuntimeError(f"Nothing was started: the device is locked, its screen is off or a system panel is open. Only the user may change that. In front: {front}")
    start = shlex.quote(icon[1])
    if url := load_config()["android"].get("start_url"):  # past the launcher of a development build; -n: only this app can open it
        start = f"-n {start} -a android.intent.action.VIEW -d {shlex.quote(url)}"
    adb_shell(f"am start -S {start}")
    deadline = time.time() + args.timeout
    while True:
        try:
            nodes = android_nodes()
            why = "" if any(android_labels(n) or n.get("clickable") == "true" for n in nodes) else "It is in front, but shows no text or button."
        except RuntimeError as exc:
            why = str(exc)
        if not why:
            return android_show(nodes)
        if time.time() > deadline:
            raise RuntimeError(f"{pkg} did not show its first screen within {args.timeout} s. {why}")
        time.sleep(1)


def cmd_android_tap(args: argparse.Namespace) -> None:
    nodes = android_nodes()
    if args.id is not None:
        hits = [n for n in nodes if args.id in (android_id(n), n.get("resource-id"))]
    else:
        text = " ".join(args.text.split())
        hits = [n for n in nodes if text in android_labels(n)] or [n for n in nodes if any(text.lower() in v.lower() for v in android_labels(n))]
    hits = [n for n in hits if sum(c in hits for c in n.iter()) == 1]  # a button and the text inside it are one element
    picked = [n for i, n in enumerate(hits) if args.nth in (None, i)]
    if len(picked) != 1:
        raise RuntimeError("\n".join([f"Nothing was tapped: {len(hits)} elements match{', choose one with --nth' if hits else ''}.",
                                      *(f"{i}: {android_line(n)}" for i, n in enumerate(hits))]))
    x1, y1, x2, y2 = android_box(picked[0])
    x, y = (x1 + x2) // 2, (y1 + y2) // 2
    android_input(f"tap {x} {y}", (x, y))
    print(f"tapped {android_line(picked[0])}")


def cmd_android_type(args: argparse.Namespace) -> None:
    if not re.fullmatch(r"[ -~]+", args.text):
        raise RuntimeError("Nothing was typed: adb can only type ASCII characters.")
    if args.clear:
        android_input("keycombination KEYCODE_CTRL_LEFT KEYCODE_A")
        android_input("keyevent KEYCODE_DEL")
    for part in re.split(r"(?<=%)(?=s)", args.text):  # `input` turns "%s" into a space
        android_input(f"text {shlex.quote(part)}")


def cmd_android_screenshot(args: argparse.Namespace) -> None:
    """Save the screen under qa/local/runs/, like browser_take_screenshot. `pick` has created the run's folder there."""
    target = path_inside(LOCAL_DIR / "runs", args.filename)
    if target.suffix.lower() != ".png":
        raise RuntimeError(f"Not a .png file name: {args.filename}")
    android_guard()
    out = adb("exec-out", "screencap -p")
    start = out.find(b"\x89PNG\r\n")  # a device with two displays prints a warning first
    if start < 0:
        raise RuntimeError(f"No screenshot: {out.decode('utf-8', 'replace').strip()[:300]}")
    target.write_bytes(out[start:])
    print(target.relative_to(REPO_ROOT.resolve()).as_posix())


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(description="Persona-QA: Role-Playing Exploratory QA & Security Audit CLI")
    sub = p.add_subparsers(dest="cmd", required=True)

    sub.add_parser("sync", help="Sync qa/usecases/*.jsonl into local SQLite FTS5 DB")
    sub.add_parser("export-md", help="Export use cases to qa/usecases_md/*.md + local STATUS.md")
    sub.add_parser("stats", help="Show QA coverage and local execution statistics")

    pr = sub.add_parser("roles", help="List configured user personas and test accounts")
    pr.add_argument("--role")
    pr.add_argument("--format", choices=["table", "json"], default="table")

    pu = sub.add_parser("upsert-uc", help="Upsert use case(s) from JSON/JSONL file or stdin")
    pu.add_argument("--file")

    pdl = sub.add_parser("delete-uc", help="Remove use cases by id and/or chapter (test history is kept)")
    pdl.add_argument("--id", help="comma-separated ids")
    pdl.add_argument("--chapter", help="exact chapter name; matched like the file name, so 'Login' = 'login'")

    pmc = sub.add_parser("mail-check", help="May the app send mail to this address? exit 0 yes, 3 no")
    pmc.add_argument("--address", required=True)

    pq = sub.add_parser("query", help="Search use cases via full-text search, filters, or SQL WHERE")
    pq.add_argument("--search", "-s")
    pq.add_argument("--id")
    pq.add_argument("--role", "-r")
    pq.add_argument("--chapter", "-c")
    pq.add_argument("--section")
    pq.add_argument("--type", choices=["happy_path", "edge_case", "negative", "permissions"])
    pq.add_argument("--priority", choices=["P1", "P2", "P3", "p1", "p2", "p3"])
    pq.add_argument("--status", choices=["untested", "tested", "passed", "failed", "stale"])
    pq.add_argument("--stale-days", type=int, default=7)
    pq.add_argument("--where")
    pq.add_argument("--limit", type=int, default=100)
    pq.add_argument("--format", choices=["table", "json", "md"], default="table")

    ps = sub.add_parser("sql", help="Execute a read-only SQL query against qa/local/usecases.db")
    ps.add_argument("query")
    ps.add_argument("--format", choices=["table", "json"], default="table")

    pp = sub.add_parser("pick", help="Pick N random eligible use cases not tested within cooldown days")
    pp.add_argument("--count", "-n", type=int)
    pp.add_argument("--days", "-d", type=int)
    pp.add_argument("--id")
    pp.add_argument("--role", "-r")
    pp.add_argument("--chapter", "-c")
    pp.add_argument("--section")
    pp.add_argument("--type", choices=["happy_path", "edge_case", "negative", "permissions"])
    pp.add_argument("--priority", choices=["P1", "P2", "P3", "p1", "p2", "p3"])
    pp.add_argument("--search", "-s")
    pp.add_argument("--where")
    pp.add_argument("--seed", type=int)

    prr = sub.add_parser("record-run", help="Record test outcome and update local last_tested timestamp")
    prr.add_argument("--uc-id", required=True)
    prr.add_argument("--result", required=True, choices=["pass", "fail", "blocked", "skipped"])
    prr.add_argument("--notes", default="")
    prr.add_argument("--account")
    prr.add_argument("--duration", type=float)
    prr.add_argument("--tested-at")
    prr.add_argument("--screenshot", action="append")
    prr.add_argument("--bug-id", action="append")
    prr.add_argument("--doc-updated", action="append", type=page_arg)

    pts = sub.add_parser("save-test", help="Turn a passing run's steps (JSON) into a Playwright test and keep it if it passes")
    pts.add_argument("--json-file", required=True)

    for alias in ("manual-sections", "wiki-sections"):
        pms = sub.add_parser(alias, help="Read manual/wiki and split into smallest leaf sections")
        pms.add_argument("--chapter")

    for alias in ("manual-read", "wiki-read"):
        pmr = sub.add_parser(alias, help="Read a manual/wiki page")
        pmr.add_argument("--page", required=True, type=page_arg)

    for alias in ("manual-update", "wiki-update"):
        pmu = sub.add_parser(alias, help="Append an AI-discovered undocumented feature to manual/wiki")
        pmu.add_argument("--page", required=True, type=page_arg)
        pmu.add_argument("--title", required=True)
        pmu.add_argument("--under-heading")
        pmu.add_argument("--content")
        pmu.add_argument("--content-file")
        pmu.add_argument("--screenshot")
        pmu.add_argument("--uc-id")

    pbr = sub.add_parser("bug-report", help="File a deduplicated bug (or comment on duplicate) in configured tracker")
    pbr.add_argument("--json-file")
    pbr.add_argument("--title")
    pbr.add_argument("--step", action="append")
    pbr.add_argument("--actual")
    pbr.add_argument("--expected")
    pbr.add_argument("--uc-id")
    pbr.add_argument("--role")
    pbr.add_argument("--account")
    pbr.add_argument("--severity", help='default: the JSON file\'s value, else "3 - Medium"')
    pbr.add_argument("--priority", type=int, help="default: the JSON file's value, else 2")
    pbr.add_argument("--screenshot", action="append")
    pbr.add_argument("--system-info", default="")
    pbr.add_argument("--iteration")
    pbr.add_argument("--same-as", help='id of the open bug this one repeats, or "new"; needed when a similar bug, or another bug of the use case, is already open')
    pbr.add_argument("--dry-run", action="store_true")

    sub.add_parser("audit-init", help="Create qa/security/<timestamp>/ with a pinned copy of the security-audit skill")
    pvr = sub.add_parser("vuln-report", help="Publish confirmed security vulnerabilities to tracker + local DB")
    pvr.add_argument("--findings-file")
    pvr.add_argument("--audit-dir")
    pvr.add_argument("--title")
    pvr.add_argument("--severity", default="Medium")
    pvr.add_argument("--category", default="security")
    pvr.add_argument("--file-path")
    pvr.add_argument("--lines")
    pvr.add_argument("--summary")
    pvr.add_argument("--remediation")
    pvr.add_argument("--iteration")
    pvr.add_argument("--dry-run", action="store_true")

    pst = sub.add_parser("stack-ensure", help="Start Docker / application stack and wait for healthchecks")
    pst.add_argument("--reset-db", action="store_true")
    pst.add_argument("--timeout", type=int)

    sub.add_parser("install-claude-settings", help="Pre-approve the tools the QA skills use in .claude/settings.json")
    sub.add_parser("claude-allow", help="Print the pre-approved tool rules, one per line (for --allowedTools)")
    sub.add_parser("claude-deny", help="Print the forbidden tools, one per line (for --disallowedTools)")
    pre = sub.add_parser("role-ensure", help="Verify or provision role test account")
    pre.add_argument("--role", required=True)
    pre.add_argument("--account")

    pal = sub.add_parser("android-launch", help="Android: restart the app, wait for its first screen and list it")
    pal.add_argument("--timeout", type=int, default=180)  # the first start of a new development build took 62 s
    sub.add_parser("android-snapshot", help="Android: list the elements on the screen: position, type, text, #id, state")
    pat = sub.add_parser("android-tap", help="Android: tap one element")
    which = pat.add_mutually_exclusive_group(required=True)
    which.add_argument("--text", type=page_arg, help="its text or label, or a part of it")
    which.add_argument("--id")
    pat.add_argument("--nth", type=int, help="which one, counted from 0, when several match")
    pay = sub.add_parser("android-type", help="Android: type ASCII text into the focused field")
    pay.add_argument("--text", required=True, type=page_arg)
    pay.add_argument("--clear", action="store_true", help="empty the field first (Android 12 or later)")
    pas = sub.add_parser("android-swipe", help="Android: scroll or drag; the same point twice is a tap, with --ms 1000 a long press")
    for name in ("x1", "y1", "x2", "y2"):
        pas.add_argument(name, type=int)
    pas.add_argument("--ms", type=int, default=300)
    pak = sub.add_parser("android-key", help="Android: press a key")
    pak.add_argument("key", choices=ANDROID_KEYS)
    pah = sub.add_parser("android-screenshot", help="Android: save the screen as a PNG under qa/local/runs/")
    pah.add_argument("--filename", required=True, help="<run_ts>/<name>.png")

    return p


COMMANDS = {
    "sync": cmd_sync,
    "export-md": cmd_export_md,
    "stats": cmd_stats,
    "roles": cmd_roles,
    "upsert-uc": cmd_upsert_uc,
    "delete-uc": cmd_delete_uc,
    "mail-check": cmd_mail_check,
    "query": cmd_query,
    "sql": cmd_sql,
    "pick": cmd_pick,
    "record-run": cmd_record_run,
    "save-test": cmd_save_test,
    "manual-sections": cmd_manual_sections,
    "wiki-sections": cmd_manual_sections,
    "manual-read": cmd_manual_read,
    "wiki-read": cmd_manual_read,
    "manual-update": cmd_manual_update,
    "wiki-update": cmd_manual_update,
    "bug-report": cmd_bug_report,
    "audit-init": cmd_audit_init,
    "vuln-report": cmd_vuln_report,
    "stack-ensure": cmd_stack_ensure,
    "role-ensure": cmd_role_ensure,
    "android-launch": cmd_android_launch,
    "android-snapshot": lambda _args: android_show(android_nodes()),
    "android-tap": cmd_android_tap,
    "android-type": cmd_android_type,
    "android-swipe": lambda args: android_input(f"swipe {args.x1} {args.y1} {args.x2} {args.y2} {args.ms}", (args.x1, args.y1)),
    "android-key": lambda args: android_input(f"keyevent KEYCODE_{args.key}"),
    "android-screenshot": cmd_android_screenshot,
    "install-claude-settings": cmd_install_claude_settings,
    "claude-allow": lambda _args: print("\n".join(CLAUDE_ALLOW)),
    "claude-deny": lambda _args: print("\n".join(CLAUDE_DENY)),
}


def main() -> None:
    # On Windows a piped stdout uses the ANSI code page, so one "→" in a manual crashed manual-sections and
    # Claude Code, which reads UTF-8, got every other non-ASCII letter garbled.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    parser = build_parser()
    args = parser.parse_args()
    try:
        COMMANDS[args.cmd](args)
    except (RuntimeError, sqlite3.Error, json.JSONDecodeError, OSError) as exc:
        print(f"error: {exc}", file=sys.stderr)  # a clear line for the agent, not a traceback
        sys.exit(1)


if __name__ == "__main__":
    main()
