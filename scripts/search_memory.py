#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""search_memory.py — Phase 1 hybrid index retrieval.

Reads a v2 index or a legacy 5-column index (read-only) and returns:
  - full compact entries when the active index is small;
  - scored candidates (<= limit, default 5) when large.

Legacy 5-column rows are mapped by position:
  编号/形状名/信号/红线/详情 -> id/name/signal/redline/path
  scope=global, status=provisional; no write-back is performed.

Unsupported index layouts fail loudly; they are never treated as empty.
The script only returns index fields and relative paths; it does not return
case bodies.  Semantic judgement remains with the model.
"""
import argparse
import json
import os
import re
import sys

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

import casebook_model as model

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

DEFAULT_THRESHOLD = 200
DEFAULT_LIMIT = 5


class SearchError(Exception):
    pass


def load_config(casebook, config_path=None):
    path = config_path or os.path.join(casebook, "config", "settings.json")
    if not os.path.isfile(path):
        return {}
    try:
        data = json.load(open(path, encoding="utf-8"))
    except (OSError, ValueError) as error:
        raise SearchError("无法读取配置 {}：{}".format(path, error))
    return data if isinstance(data, dict) else {}


LEGACY_COLUMNS = 5
V2_COLUMNS = 7


def _split_table_cells(line):
    return [cell.strip() for cell in re.split(r"(?<!\\)\|", line.strip())[1:-1]]


def _table_headers(text):
    headers = []
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = _split_table_cells(stripped)
        if len(cells) >= 2 and cells[0] == "编号" and any("详情" in cell for cell in cells[1:]):
            headers.append((lineno, cells))
    return headers


def detect_index_format(text):
    """Return v2, legacy, or empty. Any other layout raises SearchError."""
    if not text.strip():
        return "empty"
    headers = _table_headers(text)
    if not headers:
        raise SearchError("找不到索引表头（需包含“编号”和“详情”列）；无法识别索引格式")
    formats = set()
    for lineno, cells in headers:
        has_scope = any(cell == "scope" for cell in cells)
        has_status = any(cell == "status" for cell in cells)
        if has_scope or has_status:
            if not (has_scope and has_status):
                raise SearchError("第 {} 行表头 scope/status 不完整；不支持的索引格式".format(lineno))
            if len(cells) != V2_COLUMNS:
                raise SearchError("第 {} 行 v2 表头列数={}（只支持 {} 列）".format(
                    lineno, len(cells), V2_COLUMNS))
            if cells[4] != "scope" or cells[5] != "status":
                raise SearchError(
                    "第 {} 行 v2 表头顺序不支持（需 编号/形状名/信号/红线/scope/status/详情）".format(lineno))
            formats.add("v2")
            continue
        if len(cells) == LEGACY_COLUMNS:
            if not ("形状名" in cells[1] and "信号" in cells[2]
                    and "红线" in cells[3] and "详情" in cells[4]):
                raise SearchError(
                    "第 {} 行 5 列表头字段不匹配；只支持 legacy（编号/形状名/信号/红线/详情）".format(lineno))
            formats.add("legacy")
            continue
        raise SearchError("第 {} 行不支持的索引表头：{} 列（只支持 v2 {} 列或 legacy {} 列）".format(
            lineno, len(cells), V2_COLUMNS, LEGACY_COLUMNS))
    if len(formats) > 1:
        raise SearchError("索引混用多种表头格式（{}）；不支持混合索引".format(
            "、".join(sorted(formats))))
    return formats.pop()


def validate_index_rows(text, index_format):
    """Reject malformed case rows instead of silently skipping them."""
    if index_format == "empty":
        return
    expected = V2_COLUMNS if index_format == "v2" else LEGACY_COLUMNS
    for lineno, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith("|"):
            continue
        cells = _split_table_cells(stripped)
        if len(cells) < 2 or not re.match(r"^[CD]-\d+$", cells[0]):
            continue
        if len(cells) != expected:
            raise SearchError("第 {} 行案例行列数={}（{} 索引要求 {} 列）：{}".format(
                lineno, len(cells), index_format, expected, stripped[:120]))
        link = model.LINK_RE.search(cells[-1])
        if not link:
            raise SearchError("第 {} 行案例行缺少详情链接：{}".format(lineno, stripped[:120]))
        path = link.group(2).strip()
        if cells[0] not in path:
            raise SearchError("第 {} 行详情链接与编号不匹配：{} -> {}".format(
                lineno, cells[0], path))


def read_rows(casebook):
    index_path = os.path.join(casebook, "00_index.md")
    if not os.path.isfile(index_path):
        raise SearchError("索引不存在：{}".format(index_path))
    try:
        text = model.read_text(index_path)
    except (OSError, UnicodeError) as error:
        raise SearchError("无法读取索引 {}：{}".format(index_path, error))
    index_format = detect_index_format(text)
    validate_index_rows(text, index_format)
    index = model.parse_index_text(text)
    index["format"] = index_format
    return index


def enrich_rows(casebook, rows):
    """Add missing flag and metadata from case files for filtering/ranking."""
    for row in rows:
        rel = row.get("path", "")
        path = os.path.join(casebook, rel.replace("/", os.sep)) if rel else ""
        if not path or not os.path.isfile(path):
            row["missing"] = True
            continue
        row["missing"] = False
        try:
            case = model.parse_case_file(path)
        except (model.ModelError, OSError, UnicodeError):
            continue
        row["project"] = case.get("project")
        row["tags"] = case.get("tags") or []
        row["updated_at"] = case.get("updated_at")


def scope_filter(rows, scope, project):
    selected = []
    for row in rows:
        row_scope = row.get("scope", "global")
        row_project = row.get("project")
        if project:
            if scope == "project":
                if row_scope != "project" or row_project != project:
                    continue
            elif scope == "global":
                if row_scope != "global":
                    continue
            else:
                if row_scope == "project" and row_project != project:
                    continue
        else:
            if row_scope != "global":
                continue
        selected.append(row)
    return selected


def compact(row):
    return {
        "id": row.get("id"),
        "name": row.get("name"),
        "scope": row.get("scope", "global"),
        "status": row.get("status", "provisional"),
        "path": row.get("path"),
        "signal": row.get("signal", ""),
        "redline": row.get("redline", ""),
        "missing": bool(row.get("missing")),
    }


def search(casebook, query, scope="all", project=None, limit=5,
           include_inactive=False, threshold=None, config_path=None):
    config = load_config(casebook, config_path)
    threshold = int(threshold if threshold is not None
                    else config.get("index_full_read_threshold", DEFAULT_THRESHOLD))
    if threshold < 1:
        raise SearchError("threshold 必须是正整数")
    limit = int(limit if limit is not None
                else config.get("max_case_details", DEFAULT_LIMIT))
    if limit < 1 or limit > 20:
        raise SearchError("limit 必须在 1~20")
    if scope not in ("all", "global", "project"):
        raise SearchError("scope 只能是 all/global/project")
    if scope == "project" and not project:
        raise SearchError("--scope project 需要 --project")
    index = read_rows(casebook)
    index_format = index.get("format", "unknown")
    warnings = []
    if index_format == "empty":
        warnings.append("索引为空：没有可检索的表头")
    rows = index.get("rows", [])
    enrich_rows(casebook, rows)
    active = [row for row in rows if row.get("status") in model.ACTIVE_STATUSES]
    if index_format != "empty" and not rows:
        warnings.append("索引没有案例行")
    if not query.strip() and len(active) >= threshold:
        raise SearchError("大索引模式必须提供 --query")
    mode = "full_index" if len(active) < threshold else "filtered"
    scoped = scope_filter(rows if include_inactive else active, scope, project)
    entries = []
    if mode == "full_index":
        entries = [compact(row) for row in model.sort_rows(scoped)]
    if query.strip():
        candidates = model.rank_rows(rows, query, limit=limit,
                                     include_inactive=include_inactive,
                                     project=project, scope=scope,
                                     casebook=casebook)
    else:
        candidates = []
    for item in candidates:
        rel = item.get("path", "")
        path = os.path.join(casebook, rel.replace("/", os.sep)) if rel else ""
        item["missing"] = not (path and os.path.isfile(path))
        if item["missing"]:
            warnings.append("案例文件缺失：{} -> {}".format(
                item.get("id"), rel or "(空路径)"))
    for row in scoped:
        if row.get("missing"):
            warnings.append("案例文件缺失：{} -> {}".format(
                row.get("id"), row.get("path") or "(空路径)"))
    warnings = list(dict.fromkeys(warnings))
    return {
        "schema": "ai-experience-library-search-v1",
        "casebook": os.path.abspath(casebook),
        "query": query,
        "mode": mode,
        "index_format": index_format,
        "threshold": threshold,
        "index_total": len(rows),
        "active_total": len(active),
        "returned": len(candidates),
        "entries": entries,
        "candidates": candidates,
        "warnings": warnings,
    }


def render_text(result):
    lines = [
        "MODE {} format={} query={!r} index={} active={} threshold={}".format(
            result["mode"], result.get("index_format", "unknown"),
            result["query"], result["index_total"],
            result["active_total"], result["threshold"]),
    ]
    if result["mode"] == "full_index":
        lines.append("ENTRIES {}".format(len(result["entries"])))
        for row in result["entries"]:
            marker = " MISSING" if row.get("missing") else ""
            lines.append("  {} [{}] {} -> {}{}".format(
                row["id"], row["status"], row["name"], row["path"], marker))
    lines.append("CANDIDATES {}".format(result["returned"]))
    for item in result["candidates"]:
        marker = " MISSING" if item.get("missing") else ""
        lines.append("  {} score={} matched={} {} -> {}{}".format(
            item["id"], item["score"], ",".join(item.get("matched", [])),
            item["name"], item["path"], marker))
    for warning in result.get("warnings", []):
        lines.append("WARN " + warning)
    return "\n".join(lines)


def selftest():
    import tempfile
    test_root = os.path.expanduser("~/.ai-casebook-test")
    os.makedirs(test_root, exist_ok=True)
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="search-selftest-", dir=test_root) as temp:
        base = os.path.join(temp, "book")
        os.makedirs(os.path.join(base, "cases", "_drafts"))
        os.makedirs(os.path.join(base, "archive"))
        model.write_text(os.path.join(base, "cases", "_drafts", "README.md"),
                         "# _drafts/\n\n当前草稿数：0\n")
        now = model.now_iso_us()
        cases = [
            ("C-001", "环境检测假阳性", "环境", "global", "provisional", None),
            ("C-002", "退出码撒谎", "退出码", "global", "verified", None),
            ("C-003", "旧产物", "构建产物", "project", "archived", "demo"),
            ("C-004", "项目专属形状", "项目专属关键词", "project", "provisional", "demo"),
            ("C-034", "编号命中夹具", "编号命中", "global", "provisional", None),
        ]
        rows = []
        for cid, name, keyword, scope, status, project in cases:
            meta = {
                "schema": "2", "id": cid, "name": name, "scope": scope,
                "project": project or "null", "status": status,
                "confidence": "medium" if status == "verified" else "low",
                "source": "execution_failure", "created_at": now,
                "updated_at": now, "hit_count": "0", "tags": keyword,
                "related": "null", "playbook": "null",
            }
            text = model.insert_metadata("""# {} {}

**信号**：{} 现象。

**事故**：临时自测。

**根因**：临时自测。

**红线**：先验证再宣称。

*变体*：无
""".format(cid, name, keyword), meta)
            path = os.path.join(base, "cases", "{}_{}.md".format(cid, name))
            model.write_text(path, text)
            case = model.parse_case_file(path)
            case["file"] = os.path.basename(path)
            rows.append(model.index_row_from_case(case))
        model.write_text(os.path.join(base, "00_index.md"),
                         model.render_index(rows, "seed", "无"))
        result = search(base, "环境检测假阳性", threshold=200)
        check(result["mode"] == "full_index" and result["entries"], "小索引返回全文精简索引")
        check(result["candidates"] and result["candidates"][0]["id"] == "C-001",
              "查询命中 C-001")
        for query in ("C-034", "c-034"):
            by_id = search(base, query, threshold=200)
            check(by_id["candidates"] and by_id["candidates"][0]["id"] == "C-034"
                  and "id" in by_id["candidates"][0]["matched"],
                  "编号精确检索命中 C-034（{}）".format(query))
        check(search(base, "C-999", threshold=200)["candidates"] == [],
              "不存在编号返回空")
        mixed = search(base, "C-002 退出码", threshold=200)
        check(mixed["candidates"] and mixed["candidates"][0]["id"] == "C-002",
              "编号+关键词混合查询正常")
        check(all(item["status"] != "archived" for item in result["candidates"]),
              "默认排除 archived")
        result2 = search(base, "今天天气", threshold=200)
        check(result2["candidates"] == [], "无关查询候选为空")
        result3 = search(base, "构建产物", threshold=1)
        check(result3["mode"] == "filtered" and result3["entries"] == [],
              "阈值触发 filtered 模式")
        check(search(base, "构建产物", threshold=1, include_inactive=True,
                     project="demo")["candidates"],
              "include-inactive 可纳入 archived")
        result4 = search(base, "", threshold=200)
        check(result4["mode"] == "full_index" and not result4["candidates"],
              "空 query 返回全文索引且无候选")
        result5 = search(base, "退出码", threshold=200)
        check(result5["candidates"][0]["id"] == "C-002", "verified 优先排序")
        check(not search(base, "项目专属关键词", threshold=200)["candidates"],
              "无 --project 时项目经验不泄漏")
        project_result = search(base, "项目专属关键词", threshold=200, project="demo")
        check(project_result["candidates"] and project_result["candidates"][0]["id"] == "C-004",
              "--project 可检索所属项目经验")
        check(result["index_format"] == "v2", "v2 索引格式识别")

        def write_legacy_case(root, case_id, name, signal):
            path = os.path.join(root, "cases", "{}_{}.md".format(case_id, name))
            model.write_text(path, """# {} {}

**信号**：{}

**事故**：临时自测。

**根因**：临时自测。

**红线**：先验证再宣称。

*变体*：
- 2026-11-26：首次证据（临时自测）
""".format(case_id, name, signal))
            return path

        legacy = os.path.join(temp, "legacy-book")
        os.makedirs(os.path.join(legacy, "cases", "_drafts"))
        os.makedirs(os.path.join(legacy, "archive"))
        model.write_text(os.path.join(legacy, "cases", "_drafts", "README.md"),
                         "# _drafts/\n\n当前草稿数：0\n")
        write_legacy_case(legacy, "C-001", "环境检测假阳性", "环境 现象。")
        write_legacy_case(legacy, "C-002", "退出码撒谎", "退出码 现象。")
        model.write_text(os.path.join(legacy, "00_index.md"), """# CASEBOOK v2 · 00_index

> legacy 5 列自测

## §A

| 编号 | 形状名 | 信号（什么现象=踩了这个坑） | 红线（≤30字级） | 详情 |
|---|---|---|---|---|
| C-001 | 环境检测假阳性 | 环境 现象。 | 先验证再宣称。 | [C-001](cases/C-001_环境检测假阳性.md) |
| C-002 | 退出码撒谎 | 退出码 现象。 | 先种坏值见红。 | [C-002](cases/C-002_退出码撒谎.md) |
| C-003 | 缺失文件案例 | 缺失 现象。 | 先检查文件。 | [C-003](cases/C-003_缺失文件案例.md) |

**对账行**：索引条目数 = 3 = 详情文件数（不含 _drafts/）= 3。
**健康行**：当前：X=0 / Y=0 / Z=0
**转正链**：无
""")
        legacy_result = search(legacy, "环境", threshold=200)
        check(legacy_result["index_format"] == "legacy", "legacy 5 列索引被识别")
        check(legacy_result["mode"] == "full_index" and len(legacy_result["entries"]) == 3,
              "legacy 小索引返回 3 条 entries")
        check(any(item["id"] == "C-001" for item in legacy_result["candidates"]),
              "legacy 关键词命中 C-001")
        missing_entry = next(item for item in legacy_result["entries"] if item["id"] == "C-003")
        check(missing_entry["missing"] is True, "缺失案例文件标记 missing")
        check(any("C-003" in warning for warning in legacy_result["warnings"]),
              "缺失案例文件给出 warning")
        legacy_by_id = search(legacy, "C-002", threshold=200)
        check(legacy_by_id["candidates"] and legacy_by_id["candidates"][0]["id"] == "C-002",
              "legacy 编号精确命中 C-002")
        legacy_empty_query = search(legacy, "", threshold=200)
        check(len(legacy_empty_query["entries"]) == 3 and not legacy_empty_query["candidates"],
              "legacy 空 query 返回全文 entries")

        empty_book = os.path.join(temp, "empty-book")
        os.makedirs(os.path.join(empty_book, "cases", "_drafts"))
        os.makedirs(os.path.join(empty_book, "archive"))
        model.write_text(os.path.join(empty_book, "00_index.md"), "")
        empty_result = search(empty_book, "", threshold=200)
        check(empty_result["index_format"] == "empty" and empty_result["entries"] == [],
              "空索引安全返回空 entries")
        check(bool(empty_result["warnings"]), "空索引给出 warning")

        no_header_book = os.path.join(temp, "no-header-book")
        os.makedirs(os.path.join(no_header_book, "cases", "_drafts"))
        os.makedirs(os.path.join(no_header_book, "archive"))
        model.write_text(os.path.join(no_header_book, "00_index.md"), "# no table\n")
        try:
            search(no_header_book, "", threshold=200)
        except SearchError as error:
            check("找不到索引表头" in str(error), "无表头索引明确报错")
        else:
            raise AssertionError("无表头索引未报错")

        bad_book = os.path.join(temp, "bad-book")
        os.makedirs(os.path.join(bad_book, "cases", "_drafts"))
        os.makedirs(os.path.join(bad_book, "archive"))
        model.write_text(os.path.join(bad_book, "00_index.md"),
                         "| 编号 | 形状名 | 信号 | 红线 | 备注 | 详情 |\n"
                         "|---|---|---|---|---|---|\n")
        try:
            search(bad_book, "", threshold=200)
        except SearchError as error:
            check("不支持" in str(error), "不支持的表头明确报错")
        else:
            raise AssertionError("不支持的表头未报错")

        malformed_book = os.path.join(temp, "malformed-book")
        os.makedirs(os.path.join(malformed_book, "cases", "_drafts"))
        os.makedirs(os.path.join(malformed_book, "archive"))
        model.write_text(os.path.join(malformed_book, "00_index.md"),
                         "| 编号 | 形状名 | 信号 | 红线 | 详情 |\n"
                         "|---|---|---|---|---|\n"
                         "| C-001 | 坏行 | 信号 | 红线 |\n")
        try:
            search(malformed_book, "", threshold=200)
        except SearchError as error:
            check("列数" in str(error), "案例行列数错误明确报错")
        else:
            raise AssertionError("案例行列数错误未报错")

        mixed_book = os.path.join(temp, "mixed-book")
        os.makedirs(os.path.join(mixed_book, "cases", "_drafts"))
        os.makedirs(os.path.join(mixed_book, "archive"))
        model.write_text(os.path.join(mixed_book, "00_index.md"),
                         "| 编号 | 形状名 | 信号 | 红线 | 详情 |\n"
                         "|---|---|---|---|---|\n"
                         "| C-001 | 名称 | 信号 | 红线 | [C-001](cases/C-001_名称.md) |\n"
                         "| 编号 | 形状名 | 信号 | 红线 | scope | status | 详情 |\n"
                         "|---|---|---|---|---|---|---|\n")
        try:
            search(mixed_book, "", threshold=200)
        except SearchError as error:
            check("混合" in str(error), "混合表头明确报错")
        else:
            raise AssertionError("混合表头未报错")

        print("RESULT: {} PASS".format(passed))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="ai-experience-library Phase 1 索引检索")
    parser.add_argument("--casebook")
    parser.add_argument("--query")
    parser.add_argument("--scope", choices=("all", "global", "project"), default="all")
    parser.add_argument("--project")
    parser.add_argument("--limit", type=int)
    parser.add_argument("--threshold", type=int)
    parser.add_argument("--include-inactive", action="store_true")
    parser.add_argument("--format", choices=("json", "text"), default="json")
    parser.add_argument("--config")
    parser.add_argument("--selftest", action="store_true")
    return parser


def main():
    args = build_parser().parse_args()
    if args.selftest:
        return selftest()
    if not args.casebook:
        print("FAIL 缺少 --casebook")
        return 2
    try:
        result = search(args.casebook, args.query or "", args.scope, args.project,
                        args.limit, args.include_inactive, args.threshold, args.config)
    except SearchError as error:
        message = str(error)
        print("FAIL " + message)
        format_error = any(token in message for token in
                           ("必须", "不支持", "格式", "表头", "列数", "混合"))
        return 2 if format_error else 1
    if args.format == "text":
        print(render_text(result))
    else:
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
