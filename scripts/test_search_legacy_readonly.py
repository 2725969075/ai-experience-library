#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""P0 legacy read-only search verification.

Reads the real casebook (never writes it), verifies:
  - legacy 5-column index is detected and all expected cases are returned;
  - every indexed case path exists and its detail can be parsed;
  - specified historical cases are found by keyword/ID;
  - a v2 fixture under ~/.ai-casebook-test still works;
  - the real casebook manifest is byte-identical before/after.

Test data is written only under --test-root (default ~/.ai-casebook-test).
"""
import argparse
import hashlib
import os
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import casebook_model as model
import search_memory as search_mod

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")


def sha256_file(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def manifest(root):
    entries = []
    for base, dirs, files in os.walk(root):
        dirs.sort()
        for name in sorted(files):
            path = os.path.join(base, name)
            rel = os.path.relpath(path, root).replace("\\", "/")
            entries.append((rel, os.path.getsize(path), sha256_file(path)))
    digest = hashlib.sha256()
    for rel, size, file_hash in entries:
        digest.update("{} {} {}\n".format(rel, size, file_hash).encode("utf-8"))
    return entries, digest.hexdigest()


def make_v2_fixture(test_root):
    base = os.path.join(test_root, "phase6-p0-v2")
    os.makedirs(os.path.join(base, "cases", "_drafts"), exist_ok=True)
    os.makedirs(os.path.join(base, "archive"), exist_ok=True)
    model.write_text(os.path.join(base, "cases", "_drafts", "README.md"),
                     "# _drafts/\n\n当前草稿数：0\n")
    now = model.now_iso_us()
    meta = {
        "schema": "2", "id": "C-001", "name": "v2回归夹具",
        "scope": "global", "project": "null", "status": "provisional",
        "confidence": "low", "source": "execution_failure",
        "created_at": now, "updated_at": now, "hit_count": "0",
        "tags": "v2回归", "related": "null", "playbook": "null",
    }
    text = model.insert_metadata("""# C-001 v2回归夹具

**信号**：v2 回归信号。

**事故**：临时自测。

**根因**：临时自测。

**红线**：先验证再宣称。

*变体*：
- 2026-11-26：首次证据（临时自测）
""", meta)
    model.write_text(os.path.join(base, "cases", "C-001_v2回归夹具.md"), text)
    row = {
        "id": "C-001", "name": "v2回归夹具", "signal": "v2 回归信号。",
        "redline": "先验证再宣称。", "scope": "global",
        "status": "provisional", "path": "cases/C-001_v2回归夹具.md",
    }
    model.write_text(os.path.join(base, "00_index.md"),
                     model.render_index([row], "phase6-p0 v2 fixture", "无"))
    return base


def check(condition, label, failures):
    if condition:
        print("PASS " + label)
        return 1
    print("FAIL " + label)
    failures.append(label)
    return 0


def main():
    parser = argparse.ArgumentParser(description="P0 legacy read-only search verification")
    parser.add_argument("--casebook",
                        default=os.path.expanduser("~/.ai-casebook"),
                        help="真实案例库路径（只读）")
    parser.add_argument("--expect-count", type=int, default=31)
    parser.add_argument("--test-root",
                        default=os.path.expanduser("~/.ai-casebook-test"),
                        help="测试数据根目录（默认 ~/.ai-casebook-test）")
    parser.add_argument("--skip-manifest", action="store_true")
    args = parser.parse_args()

    casebook = os.path.abspath(args.casebook)
    if not os.path.isdir(casebook):
        print("FAIL 真实案例库不存在：{}".format(casebook))
        return 2

    passed = 0
    failures = []

    before_entries = None
    before_digest = None
    if not args.skip_manifest:
        before_entries, before_digest = manifest(casebook)
        print("MANIFEST_BEFORE files={} bytes={} digest={}".format(
            len(before_entries), sum(item[1] for item in before_entries), before_digest))

    result = search_mod.search(casebook, "", threshold=200)
    passed += check(result["index_format"] == "legacy", "真实库识别为 legacy 5 列", failures)
    passed += check(result["index_total"] == args.expect_count,
                    "真实库索引条目数={}".format(args.expect_count), failures)
    passed += check(result["active_total"] == args.expect_count,
                    "真实库 active 数={}".format(args.expect_count), failures)
    passed += check(len(result["entries"]) == args.expect_count,
                    "空 query 返回 {} 条 entries".format(args.expect_count), failures)
    passed += check(not result["candidates"], "空 query 不产生候选", failures)

    print("ENTRIES {}".format(len(result["entries"])))
    detail_errors = []
    for item in result["entries"]:
        print("ENTRY {} [{}] {} -> {} missing={}".format(
            item["id"], item["status"], item["name"], item["path"], item["missing"]))
        if item["missing"]:
            detail_errors.append("{} missing".format(item["id"]))
            continue
        path = os.path.join(casebook, item["path"].replace("/", os.sep))
        if not os.path.isfile(path):
            detail_errors.append("{} file not found".format(item["id"]))
            continue
        try:
            case = model.parse_case_file(path)
        except model.ModelError as error:
            detail_errors.append("{} parse error: {}".format(item["id"], error))
            continue
        if case.get("id") != item["id"]:
            detail_errors.append("{} id mismatch: {}".format(item["id"], case.get("id")))
        for field in ("signal", "root_cause", "redline"):
            if not (case.get(field) or "").strip():
                detail_errors.append("{} empty {}".format(item["id"], field))
    passed += check(not detail_errors,
                    "{} 条详情均可读取且含信号/根因/红线".format(args.expect_count), failures)
    if detail_errors:
        for error in detail_errors[:20]:
            print("DETAIL_ERROR " + error)

    hit = search_mod.search(casebook, "环境检测假阳性", threshold=200)
    passed += check(any(item["id"] == "C-001" for item in hit["candidates"]),
                    "指定案例 C-001 可命中", failures)
    hit = search_mod.search(casebook, "退出码 假绿", threshold=200)
    passed += check(any(item["id"] == "C-008" for item in hit["candidates"]),
                    "指定案例 C-008 可命中", failures)

    os.makedirs(args.test_root, exist_ok=True)
    v2_base = make_v2_fixture(args.test_root)
    v2_result = search_mod.search(v2_base, "v2回归", threshold=200)
    passed += check(v2_result["index_format"] == "v2", "v2 夹具识别为 v2", failures)
    passed += check(any(item["id"] == "C-001" for item in v2_result["candidates"]),
                    "v2 夹具检索命中 C-001", failures)

    if not args.skip_manifest:
        after_entries, after_digest = manifest(casebook)
        print("MANIFEST_AFTER files={} bytes={} digest={}".format(
            len(after_entries), sum(item[1] for item in after_entries), after_digest))
        passed += check(before_entries == after_entries,
                        "真实库文件清单逐项一致", failures)
        passed += check(before_digest == after_digest,
                        "真实库 manifest 摘要一致", failures)
    else:
        print("MANIFEST_SKIPPED")

    print("RESULT: {} PASS, {} FAIL".format(passed, len(failures)))
    return 0 if not failures else 1


if __name__ == "__main__":
    sys.exit(main())
