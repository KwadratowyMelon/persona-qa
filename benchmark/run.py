"""Run /qa-test once against the demo app and save what it found.

python benchmark/run.py [--bugs all|none|...] [--id UC-ORD-002] [--model ...] [--max-usd 8]

Uses your Claude subscription or API key. The agent works in a temporary project that has the manual, the use cases and
Persona-QA, but not app.py or bugs.json. Compare the reported bugs with bugs.json by hand.
"""
import argparse
import datetime
import json
import os
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import threading
from pathlib import Path

import app

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent


def make_project(port: int) -> Path:
    proj = Path(tempfile.mkdtemp(prefix="orderly-"))
    subprocess.run(["git", "init", "-q", "-b", "main"], cwd=proj, check=True)
    install = ["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(ROOT / "install.ps1")] if os.name == "nt" else [str(ROOT / "install.sh")]
    subprocess.run([*install, str(proj)], check=True, stdout=subprocess.DEVNULL)
    shutil.copytree(HERE / "manual", proj / "docs/manual")
    cfg_path = proj / "qa/qa.config.json"
    cfg = json.loads(cfg_path.read_text(encoding="utf-8"))
    url = f"http://127.0.0.1:{port}"  # not localhost: Windows tries IPv6 first and waits
    cfg["project_name"] = "Orderly"
    cfg["app"].update(base_url=url, healthcheck_urls=[f"{url}/login"], auto_start_docker=False, start_command="", reset_command="")
    cfg["tracker"]["provider"] = "local"
    cfg["testing"]["default_count"] = 100  # every use case
    cfg_path.write_text(json.dumps(cfg, indent=2), encoding="utf-8")
    subprocess.run([sys.executable, "qa/qa_cli.py", "upsert-uc", "--file", str(HERE / "usecases.json")], cwd=proj, check=True, stdout=subprocess.DEVNULL)
    subprocess.run(["git", "add", "-A"], cwd=proj, check=True, capture_output=True)
    subprocess.run(["git", "-c", "user.name=demo", "-c", "user.email=demo@example.com", "commit", "-qm", "Orderly"], cwd=proj, check=True)
    return proj


def rules(proj: Path, cmd: str) -> list[str]:
    return subprocess.run([sys.executable, "qa/qa_cli.py", cmd], cwd=proj, check=True, capture_output=True, encoding="utf-8").stdout.splitlines()


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--bugs", default="all")
    ap.add_argument("--id", help="only this use case: a cheap check, not a benchmark result")
    ap.add_argument("--model", default="claude-sonnet-5-5")
    ap.add_argument("--port", type=int, default=8770)
    ap.add_argument("--max-usd", default="8")
    args = ap.parse_args()
    planted = app.parse_bugs(args.bugs)
    srv = app.serve(args.port, planted)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    proj = make_project(args.port)
    print(f"[benchmark] project: {proj}", flush=True)
    # The same call as qa/run.sh, but without your own Claude Code settings, plugins and hooks, so that runs compare.
    env = {k: v for k, v in os.environ.items() if not k.startswith(("CLAUDE", "ANTHROPIC")) or k == "ANTHROPIC_API_KEY"}
    cmd = [shutil.which("claude.exe") or shutil.which("claude") or "claude", "-p", "/qa-test" + (f" --id {args.id}" if args.id else ""), "--allowedTools", *rules(proj, "claude-allow"),
           "--disallowedTools", *rules(proj, "claude-deny"), "--mcp-config", ".mcp.json", "--strict-mcp-config", "--setting-sources", "project",
           "--model", args.model, "--output-format", "json", "--max-budget-usd", args.max_usd]
    res = subprocess.run(cmd, cwd=proj, env=env, capture_output=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL)
    (proj / "claude-output.json").write_text(res.stdout, encoding="utf-8")
    try:
        out = json.loads(res.stdout)
    except ValueError:
        raise SystemExit(f"claude failed ({res.returncode}): {res.stdout[-1500:]}{res.stderr[-1500:]}")

    db = sqlite3.connect(proj / "qa/local/usecases.db")
    db.row_factory = sqlite3.Row
    diff = subprocess.run(["git", "diff", "-U0", "--", "docs/manual"], cwd=proj, capture_output=True, encoding="utf-8").stdout
    result = {
        "date": datetime.date.today().isoformat(), "model": args.model, "planted": sorted(planted), "only": args.id,
        "cost_usd": round(out.get("total_cost_usd", 0), 2), "minutes": round(out.get("duration_ms", 0) / 60000, 1), "turns": out.get("num_turns"),
        "ended": out.get("subtype"), "denied_tools": [d.get("tool_name") for d in out.get("permission_denials", [])],
        "runs": [dict(r) for r in db.execute("SELECT uc_id, result, notes FROM test_runs ORDER BY run_id")],
        "reports": [dict(r) for r in db.execute("SELECT uc_id, external_id AS issue, tracker_action AS action, severity, title FROM local_bugs ORDER BY id")],
        "added_to_manual": [line[1:].strip() for line in diff.splitlines() if line.startswith("+#")],
    }
    path = HERE / "results" / f"{datetime.datetime.now():%Y%m%d-%H%M%S}-{args.model}.json"
    path.parent.mkdir(exist_ok=True)
    path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"[benchmark] saved: {path}")


if __name__ == "__main__":
    sys.stdout.reconfigure(encoding="utf-8")
    main()
