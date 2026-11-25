#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_forbidden_patterns.py — scan code for S2 "silent success" patterns.

Usage:
  python scripts/check_forbidden_patterns.py [PATH ...]
  python scripts/check_forbidden_patterns.py --selftest

Only code files are scanned. Documentation is skipped because it often quotes
the forbidden patterns while explaining them.

Exit: 0 = no hit; 1 = hit(s); 2 = usage error.
"""
import os
import re
import sys
import tempfile

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CODE_EXT = (".py", ".js", ".mjs", ".cjs", ".ts", ".tsx", ".jsx", ".vue",
            ".sh", ".bash", ".ps1", ".java", ".go", ".rb", ".php")

PATTERNS = [
    ("js-nullish-true", re.compile(r"\?\?\s*true\b")),
    ("js-or-true", re.compile(r"\|\|\s*true\b")),
    ("js-catch-return-true", re.compile(r"catch\s*(?:\([^)]*\))?\s*\{[^}]*return\s+true", re.S)),
    ("py-except-pass", re.compile(r"except[^\n:]*:\s*(?:\n\s+)?pass\b")),
    ("py-except-return-true", re.compile(r"except[^\n:]*:\s*(?:\n\s+)?return\s+True\b")),
    ("shell-or-true", re.compile(r"2>\s*/dev/null\s*\|\|\s*true")),
    ("shell-set-plus-e", re.compile(r"\bset\s+\+e\b")),
]

SELF = os.path.abspath(__file__)


def iter_code_files(paths):
    for base in paths:
        if os.path.isfile(base):
            if base.lower().endswith(CODE_EXT) and os.path.abspath(base) != SELF:
                yield base
            continue
        for dirpath, dirnames, filenames in os.walk(base):
            dirnames[:] = [d for d in dirnames
                           if d not in {".git", "__pycache__", ".venv", "node_modules"}]
            for name in filenames:
                p = os.path.join(dirpath, name)
                if name.lower().endswith(CODE_EXT) and os.path.abspath(p) != SELF:
                    yield p


def scan(paths):
    hits = []
    for path in iter_code_files(paths):
        try:
            lines = open(path, encoding="utf-8", errors="replace").read().splitlines()
        except OSError:
            continue
        text = "\n".join(lines)
        for label, pat in PATTERNS:
            for m in pat.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                snippet = lines[line_no - 1].strip()[:160]
                hits.append((path, line_no, label, snippet))
    return hits


def selftest():
    cases = {
        "bad.js": "const a = value ?? true;\nconst b = value || true;\n",
        "bad2.js": "try { go(); } catch (e) { return true }\n",
        "bad4.js": "try { go(); } catch { return true }\n",
        "bad.py": "try:\n    go()\nexcept Exception:\n    return True\n",
        "bad3.py": "try:\n    go()\nexcept Exception:\n    pass\n",
        "bad.sh": "cmd 2>/dev/null || true\nset +e\n",
        "good.js": "const a = value ?? fallback;\nconst b = value || fallback;\n",
    }
    with tempfile.TemporaryDirectory() as tmp:
        for name, content in cases.items():
            with open(os.path.join(tmp, name), "w", encoding="utf-8") as f:
                f.write(content)
        hits = scan([tmp])
    labels = {h[2] for h in hits}
    expected = {"js-nullish-true", "js-or-true", "js-catch-return-true",
                "py-except-return-true", "py-except-pass",
                "shell-or-true", "shell-set-plus-e"}
    missing = expected - labels

    def hit_in(name, label):
        return any(os.path.basename(h[0]) == name and h[2] == label for h in hits)

    catch_paren = hit_in("bad2.js", "js-catch-return-true")
    catch_no_paren = hit_in("bad4.js", "js-catch-return-true")
    good_clean = not any(os.path.basename(h[0]) == "good.js" for h in hits)
    ok = (not missing and good_clean and catch_paren and catch_no_paren)
    for label in sorted(labels):
        print("HIT " + label)
    if missing:
        print("MISS " + ", ".join(sorted(missing)))
    print("PASS catch (e) 带参数命中" if catch_paren else "FAIL catch (e) 带参数漏检")
    print("PASS catch 无参绑定命中" if catch_no_paren else "FAIL catch 无参绑定漏检")
    print("PASS good.js 未误报" if good_clean else "FAIL good.js 被误报")
    print("RESULT:", "GREEN" if ok else "RED")
    return 0 if ok else 1


def main():
    args = sys.argv[1:]
    if not args:
        print(__doc__.strip())
        return 2
    if args == ["--selftest"]:
        return selftest()
    hits = scan(args)
    if not hits:
        print("✓ 未发现 S2 静默成功模式")
        return 0
    for path, line_no, label, snippet in hits:
        print(f"{path}:{line_no}: [{label}] {snippet}")
    print(f"\n共 {len(hits)} 处命中")
    return 1


if __name__ == "__main__":
    sys.exit(main())
