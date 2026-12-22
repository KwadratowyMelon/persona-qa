"""Build the Agensi.io upload ZIP: a pack of qa-generate-standalone and qa-test-standalone.

The store copy differs from the repo copy (see agensi-qa-generate.md, sections 1 and 4): new
names and frontmatter, READMEs without links to the repository or a free version, and no
mention of persona-qa. Every edit asserts that it matched, so a changed source fails loudly.

    python marketplace/build_agensi_zip.py   ->   marketplace/dist/qa-tester-pack.zip
"""
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "marketplace" / "dist" / "qa-tester-pack.zip"
GEN, TEST = "docs-to-test-cases", "test-app-as-users"
RENAMES = {"qa-generate-standalone": GEN, "qa-test-standalone": TEST}

FRONTMATTER = {
    GEN: """---
name: docs-to-test-cases
description: "Turn a product's user documentation (Markdown/MDX, PDF, Word, Confluence or Notion export) into a QA test catalogue: per section and per user role, realistic happy-path, edge-case, negative and permission test cases with steps and expected results, a coverage report with the gaps and open questions in the docs, and CSV files for TestRail, Xray and Zephyr Scale. Use when asked to write test cases, QA scenarios or use cases from documentation."
summary: "Documentation in, test catalogue out: per-role test cases, a coverage report and TestRail/Xray/Zephyr CSVs."
version: 1.0.0
tags: [qa, testing, test-cases, documentation, test-management]
keywords: [test case generation, QA, user manual, TestRail, Xray, Zephyr Scale, coverage, negative testing, permissions, Confluence, Notion]
use_cases:
  - Write a regression test catalogue from an existing user manual
  - Find gaps and open questions in product documentation
  - Import ready test cases into TestRail, Xray or Zephyr Scale
  - Check role and permission rules before a release
---
""",
    TEST: """---
name: test-app-as-users
description: "Test a running web app the way its real users would: sign in as each role in a real browser (Playwright MCP), work through QA use cases from qa/usecases/*.jsonl, and file deduplicated bug reports with steps, expected vs actual and a screenshot, as Markdown files or GitHub Issues. It also notices permission leaks and undocumented features while it clicks. Reads the output of docs-to-test-cases. Use when asked to test the app, run the use cases, or do QA as a user."
summary: "An agent that signs in as each user role, clicks through your web app in a real browser and files deduplicated bug reports."
version: 1.0.0
tags: [qa, testing, browser-testing, playwright, bug-reports]
keywords: [QA agent, exploratory testing, Playwright MCP, role-based testing, permissions, bug reports, GitHub Issues, regression, web app testing]
requires: [Playwright MCP]
use_cases:
  - Run your test cases against a staging app before a release
  - Find permission leaks between user roles
  - Get reproducible bug reports with screenshots, without duplicates
  - Spot features your docs forgot to mention
---
""",
}

PACK_README = """# QA Tester Pack

Two skills that work together:

1. **docs-to-test-cases** reads your user docs (Markdown, PDF, Word, Confluence or Notion export)
   and writes per-role test cases, a coverage report and CSV files for TestRail, Xray and Zephyr.
2. **test-app-as-users** signs in to your running web app as each role, works through those test
   cases in a real browser and files deduplicated bug reports with screenshots.

```
/docs-to-test-cases docs/manual
/test-app-as-users --count 10
```

Each skill folder has its own README and example.
"""


def replace(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, f"expected exactly one match for: {old[:60]!r}"
    return text.replace(old, new)


def rename(text: str) -> str:
    for old, new in RENAMES.items():
        text = text.replace(old, new)
    return text


def skill_md(src: str, name: str) -> str:
    text = (ROOT / "skills" / src / "SKILL.md").read_text(encoding="utf-8")
    body = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)
    assert body != text, f"{src}/SKILL.md has no frontmatter"
    if name == GEN:
        body = replace(body, "(compatible with `qa-test` from persona-qa)", "(one JSON object per line)")
    return FRONTMATTER[name] + rename(body)


def readme_md(src: str, name: str) -> str:
    t = (ROOT / "skills" / src / "README.md").read_text(encoding="utf-8")
    if name == GEN:
        t = replace(t, "No database, no scripts, no packages, no pre-approved permissions.",
                    "No database, no packages, no pre-approved permissions.")
        t = re.sub(r"- \*\*Compatible\*\* with the `qa-test` skill.*?\n.*?browser\.\n", "", t, count=1)
        t = replace(t, "[Gitea](https://gitea.com/gitea/docs)", "Gitea")
        t = replace(t, "Generates cases; it does not run them. Use `qa-test` or your own runner for that.",
                    "Generates cases; it does not run them. `test-app-as-users` in this pack runs them in a browser.")
        t = replace(t, "MIT licensed. Example docs", "Example docs")
    else:
        t = replace(t, "\nMIT licensed.\n", "\n")
    return rename(t)


def build() -> Path:
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("README.md", PACK_README.encode("utf-8"))
        for src, name in (("qa-generate-standalone", GEN), ("qa-test-standalone", TEST)):
            z.writestr(f"{name}/SKILL.md", skill_md(src, name).encode("utf-8"))
            z.writestr(f"{name}/README.md", readme_md(src, name).encode("utf-8"))
            base = ROOT / "skills" / src
            for p in sorted((base / "examples").rglob("*")):
                if p.is_file():
                    data = p.read_bytes()
                    if p.suffix in (".md", ".json", ".jsonl"):
                        data = rename(data.decode("utf-8")).encode("utf-8")
                    z.writestr(f"{name}/{p.relative_to(base).as_posix()}", data)
    return OUT


def check(path: Path) -> None:
    banned = re.compile(r"persona-qa|KwadratowyMelon|qa-generate-standalone|qa-test-standalone|\bqa-test\b|qa_cli")
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        for name in (GEN, TEST):
            assert f"{name}/SKILL.md" in names and f"{name}/README.md" in names, name
            assert z.read(f"{name}/SKILL.md").decode("utf-8").startswith(f"---\nname: {name}\n")
        assert all(n == "README.md" or n.startswith((f"{GEN}/", f"{TEST}/")) for n in names)
        for n in names:
            hit = banned.search(z.read(n).decode("utf-8", errors="replace"))
            assert not hit, f"{hit.group(0)!r} left in {n}"
    print(f"{path} ok: {len(names)} files, {path.stat().st_size} bytes")


if __name__ == "__main__":
    check(build())
