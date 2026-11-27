#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sediment.py — 收尾沉淀的确定性写入管线（模型判语义，脚本管写入）。

子命令：
  probe   查重（只读）：复用 search_memory，返回候选与详情摘要
  create  新建案例：调用 manage_casebook create，随后复验文件/索引/检索
  append  追加变体：调用 manage_casebook update，随后复验 hit_count/检索

安全边界：
- 只写 v2 索引的测试库；拒绝写真实库（recall.json、~/.ai-casebook 或
  AI_EXP_LIB_REAL_CASEBOOK 指向的路径）。
- 写入路径必须位于 AI_EXP_LIB_TEST_ROOT（默认 ~/.ai-casebook-test）之下。
- 不直接改 cases/ 或 00_index.md；写入与账目校验全部交给 manage_casebook。
- 复验失败时按写入前快照回滚，并明确报告失败阶段与残留状态。
- 不判断经验价值、不判断是否同根因；这两步由模型完成。

用法：
  python scripts/sediment.py probe  --casebook <库> --query "<经验摘要>"
  python scripts/sediment.py create --casebook <库> --draft <草稿.md> --origin <来源> \
      --dedup-checked [--scope global] [--verify-query "<复验词>"]
  python scripts/sediment.py append --casebook <库> --id C-xxx --note "<新证据>" \
      [--verify-query "<复验词>"]
  python scripts/sediment.py --selftest
"""
import argparse
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
MANAGE_SCRIPT = os.path.join(HERE, "manage_casebook.py")
RECALL_CONFIG_PATH = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "recall.json")
DEFAULT_TEST_ROOT = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
SNIPPET = 120


class SedimentError(Exception):
    pass


def norm(path):
    return os.path.normcase(os.path.abspath(os.path.expanduser(path)))


def _inside(path, root):
    try:
        return os.path.commonpath([norm(path), norm(root)]) == norm(root)
    except ValueError:
        return False


def real_casebooks():
    paths = {norm("~/.ai-casebook")}
    env = os.environ.get("AI_EXP_LIB_REAL_CASEBOOK")
    if env:
        paths.add(norm(env))
    try:
        with open(RECALL_CONFIG_PATH, encoding="utf-8") as handle:
            data = json.load(handle)
        value = data.get("casebook") if isinstance(data, dict) else None
        # recall 指向测试根之外的库才按真实库拒绝；测试期两者可指向同一测试库。
        if isinstance(value, str) and value.strip() and not _inside(value, test_root()):
            paths.add(norm(value))
    except (OSError, ValueError):
        pass
    return paths


def test_root():
    return norm(os.environ.get("AI_EXP_LIB_TEST_ROOT") or DEFAULT_TEST_ROOT)


def assert_write_target(base):
    base = norm(base)
    import casebook_model as model
    if not os.path.isdir(base):
        raise SedimentError("案例库目录不存在：{}".format(base))
    index = os.path.join(base, "00_index.md")
    if not os.path.isfile(index):
        raise SedimentError("索引不存在：{}".format(index))
    parsed = model.parse_index_file(index)
    if not parsed.get("is_v2"):
        raise SedimentError("索引不是 v2（真实库/legacy 只读，拒绝写入）：{}".format(base))
    if base in real_casebooks():
        raise SedimentError("拒绝写真实库：{}".format(base))
    root = test_root()
    try:
        inside = os.path.commonpath([base, root]) == root and base != root
    except ValueError:
        inside = False
    if not inside:
        raise SedimentError("写入路径不在测试库根下（{}）：{}".format(root, base))
    return base


def snippet(value, limit=SNIPPET):
    text = re.sub(r"\s+", " ", (value or "").strip())
    return text if len(text) <= limit else text[:limit] + "…"


def probe(base, query, limit=5):
    import search_memory
    import casebook_model as model
    base = os.path.abspath(os.path.expanduser(base))
    result = search_memory.search(base, query, limit=limit)
    enriched = []
    for item in result.get("candidates") or []:
        detail = {
            "signal": "", "root_cause": "", "redline": "", "readable": False,
        }
        if item.get("path") and not item.get("missing"):
            path = os.path.join(base, item["path"].replace("/", os.sep))
            try:
                case = model.parse_case_file(path)
                detail.update({
                    "signal": snippet(case.get("signal")),
                    "root_cause": snippet(case.get("root_cause")),
                    "redline": snippet(case.get("redline")),
                    "readable": True,
                })
            except Exception:
                pass
        enriched.append({
            "id": item.get("id"),
            "name": item.get("name"),
            "score": item.get("score"),
            "matched": item.get("matched") or [],
            "path": item.get("path"),
            "missing": bool(item.get("missing")),
            "detail": detail,
        })
    return {
        "ok": True,
        "action": "probe",
        "casebook": base,
        "query": query,
        "index_format": result.get("index_format"),
        "candidates": enriched,
        "guide": "同根因用 append 追加变体；现象似但根因不同用 create 并 related；无候选直接 create",
    }


def snapshot(base):
    files = {}
    index = Path(base, "00_index.md")
    files[index] = index.read_bytes()
    for path in sorted(Path(base, "cases").glob("C-*.md")):
        files[path] = path.read_bytes()
    return files


def restore(base, snap):
    cases = Path(base, "cases")
    for path in sorted(cases.glob("C-*.md")):
        if path not in snap:
            path.unlink()
    for path, data in snap.items():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)


def run_manage(args):
    command = [sys.executable, MANAGE_SCRIPT] + args + ["--quiet"]
    result = subprocess.run(command, cwd=HERE, capture_output=True, text=True,
                            encoding="utf-8", errors="replace",
                            creationflags=CREATE_NO_WINDOW)
    return result


def find_case_path(base, case_id):
    for path in sorted(Path(base, "cases").glob("C-*.md")):
        if path.name.startswith(case_id + "_"):
            return path
    return None


def verify_created(base, case_id, path, query):
    import casebook_model as model
    import search_memory
    checks = []
    if not path or not path.is_file():
        checks.append({"name": "file_exists", "ok": False})
        return False, checks
    checks.append({"name": "file_exists", "ok": True, "bytes": path.stat().st_size})
    try:
        case = model.parse_case_file(str(path))
    except Exception as error:
        checks.append({"name": "file_parses", "ok": False,
                       "error": "{}({})".format(type(error).__name__, error)})
        return False, checks
    checks.append({"name": "file_parses", "ok": True, "id": case.get("id")})
    fields = case.get("fields") or {}
    fields_ok = all((fields.get(label) or "").strip() for label in ("信号", "事故", "根因", "红线"))
    checks.append({"name": "required_fields", "ok": fields_ok})
    index = model.parse_index_file(os.path.join(base, "00_index.md"))
    row = next((item for item in index["rows"] if item.get("id") == case_id), None)
    row_ok = bool(row) and row.get("path") == "cases/" + path.name
    checks.append({"name": "index_row", "ok": row_ok, "path": row.get("path") if row else None})
    hit_ok = False
    try:
        result = search_memory.search(base, query, limit=20,
                                      project=case.get("project"))
        hit_ok = any(item.get("id") == case_id for item in result.get("candidates") or [])
        checks.append({"name": "search_hit", "ok": hit_ok, "query": query,
                       "hits": [item.get("id") for item in result.get("candidates") or []]})
    except Exception as error:
        checks.append({"name": "search_hit", "ok": False,
                       "error": "{}({})".format(type(error).__name__, error)})
    return all(item["ok"] for item in checks), checks


def verify_appended(base, case_id, path, before_hit, query):
    import casebook_model as model
    import search_memory
    checks = []
    try:
        case = model.parse_case_file(str(path))
    except Exception as error:
        checks.append({"name": "file_parses", "ok": False,
                       "error": "{}({})".format(type(error).__name__, error)})
        return False, checks
    after_hit = case.get("hit_count")
    checks.append({"name": "hit_count", "ok": after_hit == before_hit + 1,
                   "before": before_hit, "after": after_hit})
    checks.append({"name": "variants", "ok": bool(case.get("variants")),
                   "count": len(case.get("variants") or [])})
    try:
        result = search_memory.search(base, query, limit=20,
                                      project=case.get("project"))
        hit_ok = any(item.get("id") == case_id for item in result.get("candidates") or [])
        checks.append({"name": "search_hit", "ok": hit_ok, "query": query})
    except Exception as error:
        checks.append({"name": "search_hit", "ok": False,
                       "error": "{}({})".format(type(error).__name__, error)})
    return all(item["ok"] for item in checks), checks


def _manage_failure(stage, result):
    tail = collapse_output(result.stdout + result.stderr)
    return {
        "ok": False,
        "action": stage,
        "error": "manage_casebook 退出码 {}".format(result.returncode),
        "output_tail": tail[-800:],
        "written": False,
    }


def collapse_output(text):
    return re.sub(r"\n{3,}", "\n\n", (text or "").strip())


def create(base, draft, origin, scope="global", project=None, confidence="low",
           family=None, short_name=None, tags=None, related=None, playbook=None,
           dedup_checked=False, verify_query=None, verify_hook=None):
    base = assert_write_target(base)
    if not dedup_checked:
        raise SedimentError("create 必须带 --dedup-checked，先用 probe 查重")
    draft_path = os.path.abspath(os.path.expanduser(draft))
    if not os.path.isfile(draft_path):
        raise SedimentError("草稿不存在：{}".format(draft_path))
    snap = snapshot(base)
    args = ["create", "--casebook", base, "--source", draft_path, "--origin", origin,
            "--scope", scope, "--confidence", confidence]
    if project:
        args += ["--project", project]
    if family:
        args += ["--family", family]
    if short_name:
        args += ["--short-name", short_name]
    if tags:
        args += ["--tags", tags]
    if related:
        args += ["--related", related]
    if playbook:
        args += ["--playbook", playbook]
    args += ["--dedup-checked"]
    result = run_manage(args)
    if result.returncode != 0:
        return _manage_failure("create", result)
    match = re.search(r"CREATED\s+(C-\d{3,})\b.*?path=(cases/\S+)", result.stdout)
    if not match:
        restore(base, snap)
        return {"ok": False, "action": "create", "error": "无法解析 CREATED 输出",
                "output_tail": collapse_output(result.stdout)[-800:],
                "rollback": "done", "written": False}
    case_id, rel = match.group(1), match.group(2)
    path = find_case_path(base, case_id)
    query = verify_query or ""
    if not query:
        try:
            import casebook_model as model
            case = model.parse_case_file(str(path))
            query = "{} {}".format(case.get("name") or "", case.get("signal") or "").strip()
        except Exception:
            query = case_id
    verifier = verify_hook or verify_created
    ok, checks = verifier(base, case_id, path, query)
    if not ok:
        rollback = "done"
        try:
            restore(base, snap)
        except Exception as error:
            rollback = "failed: {}: {}".format(type(error).__name__, error)
        return {
            "ok": False, "action": "create", "id": case_id, "stage": "verify",
            "checks": checks, "rollback": rollback,
            "written": rollback != "done",
            "error": "写入后复验失败；已按快照回滚" if rollback == "done"
                     else "写入后复验失败且回滚失败，需人工处理",
        }
    return {
        "ok": True,
        "action": "create",
        "id": case_id,
        "path": rel,
        "casebook": base,
        "index_updated": True,
        "search_hit": True,
        "verify_query": query,
        "checks": checks,
        "written": True,
    }


def append(base, case_id, note, verify_query=None):
    base = assert_write_target(base)
    import casebook_model as model
    path = find_case_path(base, case_id)
    if not path:
        raise SedimentError("案例不存在：{}".format(case_id))
    case = model.parse_case_file(str(path))
    if not case.get("v2"):
        raise SedimentError("legacy 案例拒绝 update：{}".format(case_id))
    if not (note or "").strip():
        raise SedimentError("append 需要 --note")
    before_hit = case.get("hit_count") or 0
    snap = snapshot(base)
    result = run_manage(["update", case_id, "--casebook", base, "--note", note])
    if result.returncode != 0:
        return _manage_failure("append", result)
    query = verify_query or "{} {}".format(case.get("name") or "", case.get("signal") or "").strip()
    ok, checks = verify_appended(base, case_id, path, before_hit, query)
    if not ok:
        rollback = "done"
        try:
            restore(base, snap)
        except Exception as error:
            rollback = "failed: {}: {}".format(type(error).__name__, error)
        return {
            "ok": False, "action": "append", "id": case_id, "stage": "verify",
            "checks": checks, "rollback": rollback,
            "written": rollback != "done",
            "error": "追加后复验失败；已按快照回滚" if rollback == "done"
                     else "追加后复验失败且回滚失败，需人工处理",
        }
    return {
        "ok": True,
        "action": "append",
        "id": case_id,
        "casebook": base,
        "hit_count": before_hit + 1,
        "index_updated": True,
        "search_hit": True,
        "verify_query": query,
        "checks": checks,
        "written": True,
    }


def emit(data, fmt):
    if fmt == "text":
        lines = ["{} {}".format("OK" if data.get("ok") else "FAIL", data.get("action", ""))]
        for key in ("id", "path", "casebook", "hit_count", "index_updated",
                    "search_hit", "stage", "error", "rollback", "written", "output_tail"):
            if key in data:
                lines.append("{}={}".format(key, data[key]))
        for item in data.get("candidates") or []:
            lines.append("{}\t{}\tscore={}\t{}".format(
                item.get("id"), item.get("name"), item.get("score"), item.get("path")))
        print("\n".join(lines))
    else:
        print(json.dumps(data, ensure_ascii=False, indent=2))
    return 0 if data.get("ok") else 1


def build_parser():
    parser = argparse.ArgumentParser(description="ai-experience-library 收尾沉淀管线")
    parser.add_argument("--selftest", action="store_true")
    sub = parser.add_subparsers(dest="command")

    probe_p = sub.add_parser("probe", help="查重并读候选详情（只读）")
    probe_p.add_argument("--casebook", required=True)
    probe_p.add_argument("--query", required=True)
    probe_p.add_argument("--limit", type=int, default=5)
    probe_p.add_argument("--format", choices=("json", "text"), default="json")

    create_p = sub.add_parser("create", help="新建案例并复验")
    create_p.add_argument("--casebook", required=True)
    create_p.add_argument("--draft", required=True)
    create_p.add_argument("--origin", required=True)
    create_p.add_argument("--scope", choices=("global", "project"), default="global")
    create_p.add_argument("--project")
    create_p.add_argument("--confidence", choices=("low", "medium", "high"), default="low")
    create_p.add_argument("--family")
    create_p.add_argument("--short-name")
    create_p.add_argument("--tags")
    create_p.add_argument("--related")
    create_p.add_argument("--playbook")
    create_p.add_argument("--dedup-checked", action="store_true")
    create_p.add_argument("--verify-query")
    create_p.add_argument("--format", choices=("json", "text"), default="json")

    append_p = sub.add_parser("append", help="追加变体并复验")
    append_p.add_argument("--casebook", required=True)
    append_p.add_argument("case_id")
    append_p.add_argument("--note", required=True)
    append_p.add_argument("--verify-query")
    append_p.add_argument("--format", choices=("json", "text"), default="json")
    return parser


def main():
    args = build_parser().parse_args()
    if args.selftest:
        return selftest()
    if not args.command:
        build_parser().print_help()
        return 2
    try:
        if args.command == "probe":
            return emit(probe(args.casebook, args.query, args.limit), args.format)
        if args.command == "create":
            return emit(create(
                args.casebook, args.draft, args.origin, args.scope, args.project,
                args.confidence, args.family, args.short_name, args.tags,
                args.related, args.playbook, args.dedup_checked,
                args.verify_query), args.format)
        if args.command == "append":
            return emit(append(args.casebook, args.case_id, args.note,
                               args.verify_query), args.format)
    except SedimentError as error:
        return emit({"ok": False, "action": args.command, "error": str(error),
                     "written": False}, args.format)
    return 2


def _write_book(root):
    import casebook_model as model
    os.makedirs(os.path.join(root, "cases", "_drafts"))
    os.makedirs(os.path.join(root, "archive"))
    model.write_text(os.path.join(root, "cases", "_drafts", "README.md"),
                     "# _drafts/\n\n当前草稿数：0\n")
    model.write_text(os.path.join(root, "00_index.md"), model.render_index([], "seed", "无"))


def _draft(path, name, signal, redline="先验证再宣称"):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(
            "# {name}\n\n**信号**：{signal}\n\n**事故**：自测构造的真实路径。\n\n"
            "**根因**：把未验证状态当成已验证。\n\n**红线**：{redline}\n\n"
            "**检查**：运行独立断言并核对退出码。\n\n*变体*：\n- 2026-01-01：首次证据\n".format(
                name=name, signal=signal, redline=redline))


def selftest():
    import tempfile

    failures = []

    def check(condition, label):
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    with tempfile.TemporaryDirectory(prefix="sediment-") as temp:
        root = os.path.join(temp, "test-root")
        os.makedirs(root)
        book = os.path.join(root, "book")
        _write_book(book)
        os.environ["AI_EXP_LIB_TEST_ROOT"] = root
        os.environ["AI_EXP_LIB_REAL_CASEBOOK"] = os.path.join(temp, "real")
        draft = os.path.join(temp, "draft.md")
        _draft(draft, "读不存在字段的断言永远绿", "断言一直绿但问题仍发生")

        result = probe(book, "读不存在字段 断言一直绿")
        check(result["ok"] and result["index_format"] == "v2", "probe 返回 v2 索引")
        check(result["candidates"] == [], "空库 probe 无候选")

        created = create(book, draft, "execution_failure", dedup_checked=True)
        check(created["ok"] and created["id"] == "C-001", "create 写入并复验通过")
        check(os.path.isfile(os.path.join(book, created["path"])), "案例文件真实存在")
        check(created["index_updated"] and created["search_hit"], "索引与检索复验通过")

        found = probe(book, "断言一直绿")
        check(any(item["id"] == "C-001" for item in found["candidates"]),
              "写入后 probe 可检索")
        check(found["candidates"][0]["detail"]["readable"], "候选详情可读")

        dup = create(book, draft, "execution_failure", dedup_checked=True)
        check(not dup["ok"] and "同形状" in dup.get("output_tail", ""),
              "同形状重复 create 被拒绝")
        check(len(list(Path(book, "cases").glob("C-*.md"))) == 1, "重复 create 未新增文件")

        appended = append(book, "C-001", "第二次同类证据")
        check(appended["ok"] and appended["hit_count"] == 1, "append 更新 hit_count")

        draft_proj = os.path.join(temp, "draft_proj.md")
        _draft(draft_proj, "项目作用域验证案例", "项目内复验检索应命中")
        project_ok = create(book, draft_proj, "execution_failure", scope="project",
                            project="demo", dedup_checked=True)
        check(project_ok["ok"] and project_ok["id"] == "C-002",
              "project 作用域案例复验检索命中")

        try:
            create(book, draft, "execution_failure", dedup_checked=False)
            check(False, "缺少 dedup-checked 被拒绝")
        except SedimentError:
            check(True, "缺少 dedup-checked 被拒绝")

        outside = os.path.join(temp, "outside")
        _write_book(outside)
        try:
            assert_write_target(outside)
            check(False, "测试根之外的库被拒绝")
        except SedimentError:
            check(True, "测试根之外的库被拒绝")

        legacy = os.path.join(root, "legacy")
        os.makedirs(os.path.join(legacy, "cases"))
        with open(os.path.join(legacy, "00_index.md"), "w", encoding="utf-8") as handle:
            handle.write("| 编号 | 形状名 | 信号 | 红线 | 详情 |\n|---|---|---|---|---|\n")
        try:
            assert_write_target(legacy)
            check(False, "legacy 库被拒绝")
        except SedimentError:
            check(True, "legacy 库被拒绝")

        os.environ["AI_EXP_LIB_REAL_CASEBOOK"] = book
        try:
            assert_write_target(book)
            check(False, "真实库路径被拒绝")
        except SedimentError:
            check(True, "真实库路径被拒绝")
        os.environ["AI_EXP_LIB_REAL_CASEBOOK"] = os.path.join(temp, "real")

        draft2 = os.path.join(temp, "draft2.md")
        _draft(draft2, "校验挡在写盘之后", "校验报红但坏文件已存在")
        before_files = sorted(p.name for p in Path(book, "cases").glob("C-*.md"))
        before_index = Path(book, "00_index.md").read_bytes()

        def failing_verifier(base, case_id, path, query):
            return False, [{"name": "injected", "ok": False}]

        failed = create(book, draft2, "execution_failure", dedup_checked=True,
                        verify_hook=failing_verifier)
        check(not failed["ok"] and failed.get("rollback") == "done",
              "复验失败触发回滚")
        after_files = sorted(p.name for p in Path(book, "cases").glob("C-*.md"))
        check(before_files == after_files, "回滚后无新案例残留")
        check(Path(book, "00_index.md").read_bytes() == before_index,
              "回滚后索引字节还原")

        bad_draft = os.path.join(temp, "bad.md")
        _draft(bad_draft, "超长红线案例", "某信号", redline="红" * 40)
        refused = create(book, bad_draft, "execution_failure", dedup_checked=True)
        check(not refused["ok"] and not refused.get("written"), "manage 拒绝时明确失败")

    os.environ.pop("AI_EXP_LIB_TEST_ROOT", None)
    os.environ.pop("AI_EXP_LIB_REAL_CASEBOOK", None)
    if failures:
        print("\n{} 项失败".format(len(failures)))
        return 1
    print("\n✓ sediment 自测全绿")
    return 0


if __name__ == "__main__":
    sys.exit(main())
