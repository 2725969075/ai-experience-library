#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_platform.py — Phase 4 hook / adherence-log checks (offline, temp only).

H1 prompt trigger hook wiring/injection
H2 non-blocking session-end observer wiring/behavior
H3 malformed hook input fails open
H4 hook output has no semantic decisions; scripted writes stay unchanged
H5 real settings / AGENTS.md untouched
H6 real settings contains no ai-experience-library hook
Plus: structured adherence log schema and anti-beautification phrases.
"""
import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
PY = sys.executable
WIRE = os.path.join(HERE, "wire_install.py")
HINT = os.path.join(HERE, "trigger_hint.py")
OBSERVE = os.path.join(HERE, "hook_observe.py")
MANAGE = os.path.join(HERE, "manage_casebook.py")
INIT = os.path.join(HERE, "init_casebook.py")
REAL_SETTINGS = os.path.expanduser("~/.qoder/settings.json")
REAL_AGENTS = os.path.expanduser("~/AGENTS.md")
LOG_PATH = os.path.join(ROOT, "docs", "test", "real-adherence-log.md")
SEMANTIC_RE = re.compile(
    r"(?i)\bC-\d{3,}\b|\b(create|update|scope=|verified|superseded|archived|status=)\b")


def sha(path):
    if not os.path.isfile(path):
        return None
    return hashlib.sha256(open(path, "rb").read()).hexdigest()


def tree_digest(root):
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            digest.update(rel.encode("utf-8"))
            digest.update(b"\0")
            digest.update(sha(path).encode("ascii"))
            digest.update(b"\n")
    return digest.hexdigest()


def run(cmd, input_text=None, env=None, timeout=60):
    return subprocess.run(cmd, input=input_text, capture_output=True, text=True,
                          encoding="utf-8", errors="replace", env=env, timeout=timeout,
                          creationflags=CREATE_NO_WINDOW)


def hook_commands(settings_path, event=None):
    if not os.path.isfile(settings_path):
        return []
    data = json.loads(Path(settings_path).read_text(encoding="utf-8"))
    hooks = data.get("hooks") if isinstance(data, dict) else None
    if not isinstance(hooks, dict):
        return []
    commands = []
    for name, groups in hooks.items():
        if event and name != event:
            continue
        for group in groups if isinstance(groups, list) else []:
            for hook in (group.get("hooks") or []) if isinstance(group, dict) else []:
                if isinstance(hook, dict):
                    commands.append(str(hook.get("command", "")))
    return commands


def init_book(path):
    result = run([PY, INIT, "--target", path])
    if result.returncode != 0:
        raise AssertionError("init_casebook failed: " + result.stdout + result.stderr)


def write_draft(path, shape):
    body = """# {shape}

**信号**：Hook 对照测试构造的形状。

**事故**：2026-11-25 临时案例库构造，用于验证 hook 不改变脚本落盘结果。

**根因**：hook 只应触发，不应写案例或做语义判断。

**红线**：hook 不写库、不做语义判断。

**检查**：相同脚本任务在有无 hook 下产生同样的案例文件。

---

*变体*：
- 2026-11-25：首次证据（Phase 4 hook 对照）
""".format(shape=shape)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(body)


def case_names(book):
    sys.path.insert(0, HERE)
    import casebook_model as model
    names = []
    case_dir = os.path.join(book, "cases")
    for name in sorted(os.listdir(case_dir)):
        if name.startswith("C-") and name.endswith(".md"):
            case = model.parse_case_file(os.path.join(case_dir, name))
            names.append((case.get("id"), case.get("name"), case.get("source")))
    return names


def selftest():
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    with tempfile.TemporaryDirectory(prefix="platform-selftest-") as temp:
        root = Path(temp)
        real_settings_before = sha(REAL_SETTINGS)
        real_agents_before = sha(REAL_AGENTS)

        # H1 prompt hook wiring + injection, no data writes
        project1 = root / "project1"
        project1.mkdir()
        wired = run([PY, WIRE, "--project-root", str(project1), "--scope", "project",
                     "--with-prompt-hook"])
        check(wired.returncode == 0, "H1 prompt hook 接线退出 0")
        settings1 = project1 / ".qoder" / "settings.json"
        check(any("trigger_hint.py" in cmd for cmd in hook_commands(str(settings1), "UserPromptSubmit")),
              "H1 临时 settings 登记 trigger_hint")
        book1 = root / "book1"
        init_book(str(book1))
        book1_before = tree_digest(str(book1))
        config1 = root / "sync-config.json"
        config1.write_text('{"marker": "h1"}\n', encoding="utf-8")
        config1_before = sha(str(config1))
        hint = run([PY, HINT],
                   input_text=json.dumps({"prompt": "Word 文件打不开", "cwd": str(project1)},
                                         ensure_ascii=False),
                   env=dict(os.environ, AI_EXP_LIB_STATE_DIR=str(root / "hint-state")))
        check(hint.returncode == 0 and "hookSpecificOutput" in hint.stdout,
              "H1 触发 hook 退出 0 且输出 JSON")
        check("additionalContext" in hint.stdout and "ai-experience-library" in hint.stdout,
              "H1 输出含触发上下文")
        check(not SEMANTIC_RE.search(hint.stdout), "H1 输出不含 C-编号/create/update 等语义指令")
        check(tree_digest(str(book1)) == book1_before and sha(str(config1)) == config1_before,
              "H1 hook 不写案例库/同步配置")

        # H2 non-blocking session-end observer
        project2 = root / "project2"
        project2.mkdir()
        wired2 = run([PY, WIRE, "--project-root", str(project2), "--scope", "project",
                      "--with-observe-hook"])
        check(wired2.returncode == 0, "H2 observe hook 接线退出 0")
        settings2 = project2 / ".qoder" / "settings.json"
        check(any("hook_observe.py" in cmd for cmd in hook_commands(str(settings2), "Stop")),
              "H2 临时 settings 登记 hook_observe")
        book2 = root / "book2"
        init_book(str(book2))
        book2_before = tree_digest(str(book2))
        observe_log = root / "observe.log"
        observed = run([PY, OBSERVE],
                       input_text=json.dumps({"hook_event_name": "Stop", "cwd": str(project2)},
                                             ensure_ascii=False),
                       env=dict(os.environ, AI_EXP_LIB_OBSERVE_LOG=str(observe_log)))
        check(observed.returncode == 0, "H2 observer 退出 0")
        check("block" not in observed.stdout.lower() and "decision" not in observed.stdout.lower(),
              "H2 observer 不输出阻断决定")
        check(observe_log.is_file() and len(observe_log.read_text(encoding="utf-8").splitlines()) == 1,
              "H2 观察日志一行")
        check(tree_digest(str(book2)) == book2_before, "H2 observer 不写案例库")

        # H3 malformed input fails open
        bad_hint = run([PY, HINT], input_text="{not-json",
                        env=dict(os.environ, AI_EXP_LIB_STATE_DIR=str(root / "bad-state")))
        check(bad_hint.returncode == 0 and "fail-open" in bad_hint.stderr,
              "H3 trigger_hint 坏输入放行")
        bad_log = root / "bad-observe.log"
        bad_observe = run([PY, OBSERVE], input_text="{not-json",
                           env=dict(os.environ, AI_EXP_LIB_OBSERVE_LOG=str(bad_log)))
        check(bad_observe.returncode == 0 and "fail-open" in bad_observe.stderr,
              "H3 hook_observe 坏输入放行")
        check(not bad_log.exists(), "H3 坏输入不写观察日志")

        # H4 no semantic decisions + scripted writes unchanged
        escalated = run([PY, HINT],
                        input_text=json.dumps({"prompt": "还是不行，又失败", "cwd": str(root / "esc")},
                                              ensure_ascii=False),
                        env=dict(os.environ, AI_EXP_LIB_STATE_DIR=str(root / "esc-state-1")))
        escalated_again = run([PY, HINT],
                              input_text=json.dumps({"prompt": "还是不行，打不开", "cwd": str(root / "esc")},
                                                    ensure_ascii=False),
                              env=dict(os.environ, AI_EXP_LIB_STATE_DIR=str(root / "esc-state-1")))
        combined_hook_text = escalated.stdout + escalated_again.stdout + observed.stdout + observed.stderr
        check(not SEMANTIC_RE.search(combined_hook_text),
              "H4 hook 输出无语义决定文本")
        book_a = root / "hook-a"
        book_b = root / "hook-b"
        init_book(str(book_a))
        init_book(str(book_b))
        draft_a = root / "draft-a.md"
        draft_b = root / "draft-b.md"
        write_draft(str(draft_a), "Hook对照形状")
        write_draft(str(draft_b), "Hook对照形状")
        env_manage = dict(os.environ, AI_EXP_LIB_SYNC_DISABLE="1")
        created_a = run([PY, MANAGE, "create", "--casebook", str(book_a),
                         "--source", str(draft_a), "--origin", "execution_failure",
                         "--scope", "global", "--confidence", "low", "--dedup-checked"],
                        env=env_manage)
        run([PY, HINT], input_text=json.dumps({"prompt": "普通任务", "cwd": str(root / "coexist")},
                                              ensure_ascii=False),
            env=dict(os.environ, AI_EXP_LIB_STATE_DIR=str(root / "coexist-state")))
        created_b = run([PY, MANAGE, "create", "--casebook", str(book_b),
                         "--source", str(draft_b), "--origin", "execution_failure",
                         "--scope", "global", "--confidence", "low", "--dedup-checked"],
                        env=env_manage)
        check(created_a.returncode == 0 and created_b.returncode == 0,
              "H4 有无 hook 的脚本写入都成功")
        check(case_names(str(book_a)) == case_names(str(book_b))
              and len(case_names(str(book_a))) == 1,
              "H4 脚本级落盘一致（不替代模型语义对照）")

        # H5 real settings/AGENTS untouched
        check(sha(REAL_SETTINGS) == real_settings_before,
              "H5 真实 settings 哈希不变")
        check(sha(REAL_AGENTS) == real_agents_before,
              "H5 真实 AGENTS.md 哈希不变")

        # H6 real settings has no legacy ai-experience-library hook
        # v2.0 起用户级可按安装指南合法接线 P1/P2（recall_hook/sediment_hook），不在此列；
        # 本项只拦未经授权写入的旧 legacy hook（trigger_hint/hook_observe/stop_gate）。
        real_commands = hook_commands(REAL_SETTINGS) if os.path.isfile(REAL_SETTINGS) else []
        markers = ("trigger_hint", "hook_observe", "stop_gate")
        check(not any(marker in cmd for cmd in real_commands for marker in markers),
              "H6 真实设置无旧 legacy hook")
        check(sha(REAL_SETTINGS) == real_settings_before,
              "H6 真实设置未被修改")

        # Adherence log schema + anti-beautification
        # docs/test/real-adherence-log.md 已随 v2.0.0 移除 docs/ 一起删除；文件缺失时本组降级为 SKIP。
        log_text = Path(LOG_PATH).read_text(encoding="utf-8") if os.path.isfile(LOG_PATH) else ""
        if not log_text:
            print("SKIP 日志防美化检查：docs/test/real-adherence-log.md 已随 docs/ 移除")
        else:
            check("每条样本必须附证据行" in log_text
                  and "不设改善目标" in log_text
                  and "记录缺口不惩罚" in log_text,
                  "日志含防美化约束")
            rows = []
            for line in log_text.splitlines():
                if line.startswith("| 2026"):
                    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
                    rows.append(cells)
            check(bool(rows) and all(len(cells) == 7 for cells in rows),
                  "日志至少一条样本且列数完整")
            check(all(cells[3] in ("0", "1") and cells[4] in ("0", "1") and cells[5] in ("0", "1")
                      for cells in rows), "日志 query/A/B 为 0/1")
            check(all(cells[6] for cells in rows), "日志每条样本有证据")
            check("## 证据" in log_text, "日志含证据区块")

        print("RESULT: {} PASS".format(passed))
    return 0


def main():
    parser = argparse.ArgumentParser(description="Phase 4 platform checks")
    parser.add_argument("--selftest", action="store_true")
    args = parser.parse_args()
    if not args.selftest:
        print("usage: python scripts/check_platform.py --selftest")
        return 2
    return selftest()


if __name__ == "__main__":
    sys.exit(main())
