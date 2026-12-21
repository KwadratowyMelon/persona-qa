"""Build the Agensi.io upload ZIP for skills/qa-generate-standalone.

The store copy differs from the repo copy (see agensi-qa-generate.md, sections 1 and 4): a new
name and frontmatter, a README without links to the repository or a free version, and no
mention of persona-qa. Every edit asserts that it matched, so a changed source fails loudly.

    python marketplace/build_agensi_zip.py   ->   marketplace/dist/docs-to-test-cases.zip
"""
import re
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SRC = ROOT / "skills" / "qa-generate-standalone"
OUT = ROOT / "marketplace" / "dist" / "docs-to-test-cases.zip"
NAME = "docs-to-test-cases"

FRONTMATTER = """---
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
"""


def replace(text: str, old: str, new: str) -> str:
    assert text.count(old) == 1, f"expected exactly one match for: {old[:60]!r}"
    return text.replace(old, new)


def skill_md() -> str:
    text = (SRC / "SKILL.md").read_text(encoding="utf-8")
    body = re.sub(r"\A---\n.*?\n---\n", "", text, count=1, flags=re.S)
    assert body != text, "SKILL.md has no frontmatter"
    body = replace(body, "(compatible with `qa-test` from persona-qa)", "(one JSON object per line)")
    return FRONTMATTER + body


def readme_md() -> str:
    t = (SRC / "README.md").read_text(encoding="utf-8")
    t = replace(t, "No database, no scripts, no packages, no pre-approved permissions.",
                "No database, no packages, no pre-approved permissions.")
    t = re.sub(r"- \*\*Compatible\*\* with the `qa-test` skill.*?\n.*?browser\.\n", "", t, count=1)
    t = replace(t, "[Gitea](https://gitea.com/gitea/docs)", "Gitea")
    t = replace(t, "Generates cases; it does not run them. Use `qa-test` or your own runner for that.",
                "Generates cases; it does not run them. Use your own runner or test tool for that.")
    t = replace(t, "MIT licensed. Example docs", "Example docs")
    t = t.replace("/qa-generate-standalone ", f"/{NAME} ")
    return t


def build() -> Path:
    files = {"SKILL.md": skill_md(), "README.md": readme_md()}
    OUT.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(OUT, "w", zipfile.ZIP_DEFLATED) as z:
        for name, text in files.items():
            z.writestr(f"{NAME}/{name}", text.encode("utf-8"))
        for p in sorted((SRC / "examples").rglob("*")):
            if p.is_file():
                z.write(p, f"{NAME}/{p.relative_to(SRC).as_posix()}")
    return OUT


def check(path: Path) -> None:
    with zipfile.ZipFile(path) as z:
        names = z.namelist()
        assert f"{NAME}/SKILL.md" in names and f"{NAME}/README.md" in names
        assert all(n.startswith(f"{NAME}/") for n in names)
        for n in names:
            text = z.read(n).decode("utf-8", errors="replace")
            for banned in ("persona-qa", "KwadratowyMelon", "qa-generate-standalone", "qa-test"):
                assert banned not in text, f"{banned!r} left in {n}"
        skill = z.read(f"{NAME}/SKILL.md").decode("utf-8")
        assert skill.startswith("---\nname: docs-to-test-cases\n")
    print(f"{path} ok: {len(names)} files, {path.stat().st_size} bytes")


if __name__ == "__main__":
    check(build())
