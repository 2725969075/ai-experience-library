#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""search_memory.py — Phase 1 hybrid index retrieval.

Reads a v2 index and returns:
  - full compact entries when the active index is small;
  - scored candidates (<= limit, default 5) when large.

The script only returns index fields and relative paths; it does not return
case bodies.  Semantic judgement remains with the model.
"""
import argparse
import json
import os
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


def read_rows(casebook):
    index_path = os.path.join(casebook, "00_index.md")
    if not os.path.isfile(index_path):
        raise SearchError("索引不存在：{}".format(index_path))
    index = model.parse_index_text(model.read_text(index_path))
    if not index.get("is_v2"):
        raise SearchError("索引不是 v2；先运行 manage_casebook.py rebuild-index --write")
    return index


def enrich_rows(casebook, rows):
    """Add project/tags/updated_at from case metadata for filtering/ranking."""
    for row in rows:
        path = os.path.join(casebook, row.get("path", "").replace("/", os.sep))
        if not os.path.isfile(path):
            continue
        try:
            case = model.parse_case_file(path)
        except model.ModelError:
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
    rows = index.get("rows", [])
    enrich_rows(casebook, rows)
    active = [row for row in rows if row.get("status") in model.ACTIVE_STATUSES]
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
    return {
        "schema": "ai-dev-gate-search-v1",
        "casebook": os.path.abspath(casebook),
        "query": query,
        "mode": mode,
        "threshold": threshold,
        "index_total": len(rows),
        "active_total": len(active),
        "returned": len(candidates),
        "entries": entries,
        "candidates": candidates,
    }


def render_text(result):
    lines = [
        "MODE {} query={!r} index={} active={} threshold={}".format(
            result["mode"], result["query"], result["index_total"],
            result["active_total"], result["threshold"]),
    ]
    if result["mode"] == "full_index":
        lines.append("ENTRIES {}".format(len(result["entries"])))
        for row in result["entries"]:
            lines.append("  {} [{}] {} -> {}".format(
                row["id"], row["status"], row["name"], row["path"]))
    lines.append("CANDIDATES {}".format(result["returned"]))
    for item in result["candidates"]:
        lines.append("  {} score={} matched={} {} -> {}".format(
            item["id"], item["score"], ",".join(item.get("matched", [])),
            item["name"], item["path"]))
    return "\n".join(lines)


def selftest():
    import tempfile
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="search-v2-selftest-") as temp:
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
        print("RESULT: {} PASS".format(passed))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="ai-dev-gate Phase 1 索引检索")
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
        print("FAIL " + str(error))
        return 2 if "必须" in str(error) else 1
    if args.format == "text":
        print(render_text(result))
    else:
        print(json.dumps(result, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
