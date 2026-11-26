#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""test_p2_sediment.py — Phase 6 / P2 脚本级回归（T1-T8 的确定性部分）。

所有写入发生在 ~/.ai-casebook-test 下的临时子库，结束后删除。
真实库只做 manifest 读取，与 fixtures/p2/real-manifest-baseline.json 对比。

用法：
  python scripts/test_p2_sediment.py [--test-root <测试根>] [--real <真实库>]
"""
import argparse
import json
import os
import shutil
import sys
import tempfile

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
if HERE not in sys.path:
    sys.path.insert(0, HERE)

import casebook_model as model
import sediment
import sediment_hook
import search_memory

DEFAULT_TEST_ROOT = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
DEFAULT_REAL = os.path.join(os.path.dirname(os.path.dirname(HERE)), ".ai-casebook")
BASELINE = os.path.join(HERE, os.pardir, "docs", "audit-phase6", "fixtures", "p2",
                        "real-manifest-baseline.json")


def tree_digest(root):
    import hashlib
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            digest.update(rel.encode("utf-8"))
            digest.update(b"\0")
            with open(path, "rb") as handle:
                digest.update(hashlib.sha256(handle.read()).hexdigest().encode("ascii"))
            digest.update(b"\n")
    return digest.hexdigest()


def draft_text(name, signal, redline="先验证再宣称"):
    return (
        "# {name}\n\n**信号**：{signal}\n\n**事故**：P2 回归夹具构造的真实路径。\n\n"
        "**根因**：把未验证状态当成已验证。\n\n**红线**：{redline}\n\n"
        "**检查**：运行独立断言并核对退出码。\n\n*变体*：\n- 2026-11-26：首次证据\n".format(
            name=name, signal=signal, redline=redline))


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--test-root", default=DEFAULT_TEST_ROOT)
    parser.add_argument("--real", default=DEFAULT_REAL)
    args = parser.parse_args()
    test_root = os.path.abspath(os.path.expanduser(args.test_root))
    real = os.path.abspath(os.path.expanduser(args.real))
    os.makedirs(test_root, exist_ok=True)

    os.environ["AI_DEV_GATE_TEST_ROOT"] = test_root
    os.environ["AI_DEV_GATE_REAL_CASEBOOK"] = real
    os.environ["AI_DEV_GATE_SEDIMENT_STATE"] = os.path.join(test_root, "_state")
    os.environ["AI_DEV_GATE_SEDIMENT_CONFIG"] = os.path.join(test_root, "_missing.json")

    passed = 0
    failed = []

    def check(condition, label, detail=""):
        nonlocal passed
        if condition:
            passed += 1
            print("PASS " + label)
        else:
            failed.append(label)
            print("FAIL " + label + ((" :: " + detail) if detail else ""))

    before_real = tree_digest(real) if os.path.isdir(real) else ""
    base = tempfile.mkdtemp(prefix="p2-harness-", dir=test_root)
    try:
        book = os.path.join(base, "book")
        sediment._write_book(book)
        scratch = os.path.join(base, "drafts")
        os.makedirs(scratch)

        # T1: 识别与查重入口可用（空库无候选）
        result = sediment.probe(book, "断言一直绿但问题仍发生")
        check(result["ok"] and result["candidates"] == [], "T1 probe 空库可用且无候选")

        # T3/T4: 自动写入 + 索引同步
        draft = os.path.join(scratch, "case1.md")
        model.write_text(draft, draft_text("读不存在字段的断言永远绿", "断言一直绿但问题仍发生"))
        created = sediment.create(book, draft, "execution_failure", dedup_checked=True)
        check(created["ok"] and created.get("id") == "C-001", "T3 create 写入成功",
              json.dumps(created, ensure_ascii=False)[:300])
        case_path = os.path.join(book, created.get("path", ""))
        case = model.parse_case_file(case_path)
        check(all((case.get("fields", {}).get(label) or "").strip()
                  for label in ("信号", "事故", "根因", "红线")),
              "T3 案例详情四段齐全")
        index = model.parse_index_file(os.path.join(book, "00_index.md"))
        check(any(row["id"] == "C-001" for row in index["rows"]), "T4 索引行已更新")
        check("索引条目数 = 1 = 详情文件数" in index["ledger"], "T4 对账行同步")

        # T2: 无价值任务过滤（短回复不触发，库不变）
        count_before = len(list(__import__("pathlib").Path(book, "cases").glob("C-*.md")))
        config = {"enabled": True, "casebook": book, "cooldown_minutes": 0,
                  "max_per_session": 3, "min_reply_chars": 80}
        should, reason, _ = sediment_hook.decide(
            {"session_id": "t2", "cwd": base, "stop_hook_active": False,
             "last_assistant_message": "今天天气不错，我们一起去公园散步吧。"},
            os.path.join(test_root, "_state"), config, book)
        count_after = len(list(__import__("pathlib").Path(book, "cases").glob("C-*.md")))
        check(not should and reason == "reply_too_short" and count_before == count_after,
              "T2 无价值短任务不触发且不写库")

        # T5: 同形状拒绝重复创建；append 追加变体
        duplicate = sediment.create(book, draft, "execution_failure", dedup_checked=True)
        check(not duplicate["ok"] and "同形状" in duplicate.get("output_tail", ""),
              "T5 同形状重复 create 被拒绝")
        count_before = len(list(__import__("pathlib").Path(book, "cases").glob("C-*.md")))
        appended = sediment.append(book, "C-001", "第二次同类证据")
        count_after = len(list(__import__("pathlib").Path(book, "cases").glob("C-*.md")))
        updated = model.parse_case_file(case_path)
        check(appended["ok"] and updated.get("hit_count") == 1
              and len(updated.get("variants") or []) >= 2 and count_before == count_after,
              "T5 append 更新变体且不新增编号")

        # T6: 不同措辞检索命中并读取详情
        found = search_memory.search(book, "断言一直显示正常 但实际缺字段", limit=5)
        ids = [item.get("id") for item in found.get("candidates") or []]
        detail = model.parse_case_file(case_path)
        check("C-001" in ids and detail.get("signal") and detail.get("root_cause")
              and detail.get("redline"), "T6 异措辞检索命中且详情可读", str(ids))

        # T7: 失败与拒绝路径
        corrupt = os.path.join(base, "corrupt")
        os.makedirs(os.path.join(corrupt, "cases"))
        model.write_text(os.path.join(corrupt, "00_index.md"),
                         "# bad\n\n| 编号 | 形状名 | 信号 | 红线 | 详情 | 说明 |\n"
                         "|---|---|---|---|---|---|\n")
        should, reason, _ = sediment_hook.decide(
            {"session_id": "t7", "cwd": base, "stop_hook_active": False,
             "last_assistant_message": "已完成脚本修复并验证通过。" * 10},
            os.path.join(test_root, "_state"), config, corrupt)
        check(not should and reason in ("casebook_bad", "casebook_legacy"),
              "T7 坏索引时 hook 跳过不阻断")
        try:
            sediment.assert_write_target(corrupt)
            check(False, "T7 坏索引写入被拒绝")
        except Exception:
            check(True, "T7 坏索引写入被拒绝")

        legacy = os.path.join(base, "legacy")
        os.makedirs(os.path.join(legacy, "cases"))
        model.write_text(os.path.join(legacy, "00_index.md"),
                         "| 编号 | 形状名 | 信号 | 红线 | 详情 |\n|---|---|---|---|---|\n")
        try:
            sediment.assert_write_target(legacy)
            check(False, "T7 legacy 库写入被拒绝")
        except Exception:
            check(True, "T7 legacy 库写入被拒绝")

        before_digest = tree_digest(book)
        draft2 = os.path.join(scratch, "case2.md")
        model.write_text(draft2, draft_text("校验挡在写盘之后", "校验报红但坏文件已存在"))

        def failing_verify(base_path, case_id, path, query):
            return False, [{"name": "injected", "ok": False}]

        injected = sediment.create(book, draft2, "execution_failure",
                                   dedup_checked=True, verify_hook=failing_verify)
        check(not injected["ok"] and injected.get("rollback") == "done"
              and injected.get("written") is False, "T7 复验失败回滚且不虚报成功")
        check(tree_digest(book) == before_digest, "T7 回滚后测试库逐字节还原")

        # T8: 真实库只读 manifest 一致
        manifest = json.load(open(BASELINE, encoding="utf-8"))
        from casebook_manifest import build
        current = build(real, scope="full")
        check(current["files"] == manifest["files"] and current["bytes"] == manifest["bytes"]
              and current["digest"] == manifest["digest"], "T8 真实库 manifest 与基线一致",
              "{} files {} bytes {} vs {} files {} bytes {}".format(
                  current["files"], current["bytes"], current["digest"][:12],
                  manifest["files"], manifest["bytes"], manifest["digest"][:12]))
        after_real = tree_digest(real) if os.path.isdir(real) else ""
        check(before_real == after_real, "T8 测试前后真实库逐字节一致")
    finally:
        shutil.rmtree(base, ignore_errors=True)
        state = os.path.join(test_root, "_state")
        shutil.rmtree(state, ignore_errors=True)

    print("\nRESULT: {} PASS, {} FAIL".format(passed, len(failed)))
    if failed:
        for item in failed:
            print("  - " + item)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
