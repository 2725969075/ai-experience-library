#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""sediment_hook.py — Stop hook：任务结束点触发「收尾沉淀判定」（不写库）。

链路：Agent 完成响应 -> Stop hook 判断是否到实质任务边界 -> 注入一次
沉淀提醒（decision=block，让 Agent 继续完成反思）-> 模型做价值判断 ->
值得记时调用 scripts/sediment.py 写入；不值得时回复「本次无需沉淀」。

边界：
- 本 hook 只触发，不判断经验价值，不检索，不写案例库/索引/配置。
- 只对配置中显式指定的可写 v2 案例库生效；库为空、legacy 或真实库一律跳过。
- stop_hook_active=true 直接放行，避免阻断循环。
- 失败 fail-open：任何异常 exit 0，不阻断用户任务，不重试。
- 状态与事件日志只写 ~/.ai-exp-lib/sediment/，不保存回复正文、查询词或本机路径。
- 触发有边界：实质任务信号 + 回复足够长 + 未含沉淀结论 + 冷却 + 会话上限。

用法：
  python scripts/sediment_hook.py --selftest
  hook 模式：从 stdin 读 JSON，向 stdout 写 decision。
"""
import datetime
import hashlib
import io
import json
import os
import subprocess
import sys
import tempfile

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

DEFAULT_CONFIG_PATH = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "sediment.json")
DEFAULT_STATE_DIR = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "sediment")

DEFAULT_COOLDOWN_MINUTES = 20
DEFAULT_MAX_PER_SESSION = 3
DEFAULT_MIN_REPLY_CHARS = 80
STATE_TTL_HOURS = 12

CONCLUSION_MARKERS = (
    "本次无需沉淀",
    "无需沉淀",
    "已沉淀",
    "已写入 C-",
    "未沉淀：",
    "未沉淀:",
)

TASK_MARKERS = (
    "已修复", "修复", "验证", "通过", "已完成", "完成", "已修改", "修改",
    "创建", "生成", "写入", "测试", "运行", "退出码", "根因", "排查",
    "构建", "部署", "重构", "检查", "删除", "安装", "迁移",
)


class SedimentHookError(Exception):
    pass


def now():
    return datetime.datetime.now()


def load_config(path=None):
    path = path or os.environ.get("AI_EXP_LIB_SEDIMENT_CONFIG") or DEFAULT_CONFIG_PATH
    if not os.path.isfile(path):
        return {}
    try:
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise SedimentHookError("无法读取配置 {}：{}".format(path, error))
    if not isinstance(data, dict):
        raise SedimentHookError("配置不是对象：{}".format(path))
    return data


def real_casebook_paths():
    paths = {os.path.abspath(os.path.join(os.path.expanduser("~"), ".ai-casebook"))}
    explicit = os.environ.get("AI_EXP_LIB_REAL_CASEBOOK")
    if explicit:
        paths.add(os.path.abspath(os.path.expanduser(explicit)))
    return paths


def resolve_casebook(config):
    explicit = os.environ.get("AI_EXP_LIB_SEDIMENT_CASEBOOK") or config.get("casebook")
    if not isinstance(explicit, str) or not explicit.strip():
        return None
    return os.path.abspath(os.path.expanduser(explicit.strip()))


def casebook_kind(path):
    """Return ('v2'|'legacy'|'missing'|'bad', reason)."""
    import casebook_model as model
    if not os.path.isdir(path):
        return "missing", "目录不存在"
    index = os.path.join(path, "00_index.md")
    if not os.path.isfile(index):
        return "missing", "索引不存在"
    try:
        parsed = model.parse_index_file(index)
    except Exception as error:
        return "bad", "索引不可解析：{}".format(type(error).__name__)
    return ("v2" if parsed.get("is_v2") else "legacy"), ""


def _state_key(payload):
    session_id = payload.get("session_id")
    if isinstance(session_id, str) and session_id.strip():
        return "s-" + hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else os.getcwd()
    return "c-" + hashlib.sha256(os.path.abspath(cwd).encode("utf-8")).hexdigest()[:16]


def _state_path(state_dir, key):
    return os.path.join(state_dir, key + ".json")


def read_state(state_dir, key):
    try:
        with io.open(_state_path(state_dir, key), encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(state_dir, key, data):
    os.makedirs(state_dir, exist_ok=True)
    with io.open(_state_path(state_dir, key), "w", encoding="utf-8", newline="\n") as handle:
        json.dump(data, handle, ensure_ascii=False, indent=2)


def _fresh(data):
    stamp = data.get("last_at")
    if not isinstance(stamp, str):
        return False
    try:
        return (now() - datetime.datetime.fromisoformat(stamp)).total_seconds() \
            < STATE_TTL_HOURS * 3600
    except ValueError:
        return False


def has_conclusion(text):
    return any(marker in text for marker in CONCLUSION_MARKERS)


def has_task_signal(text):
    return any(marker in text for marker in TASK_MARKERS)


def decide(payload, state_dir, config, casebook):
    """Return (should_block, reason, key). Pure decision; no writes."""
    key = _state_key(payload)
    if config.get("enabled") is False:
        return False, "disabled", key
    if payload.get("stop_hook_active") is True:
        return False, "stop_hook_active", key
    reply = payload.get("last_assistant_message")
    if not isinstance(reply, str) or not reply.strip():
        return False, "no_reply", key
    if not casebook:
        return False, "no_casebook", key
    kind, _reason = casebook_kind(casebook)
    if kind != "v2":
        return False, "casebook_{}".format(kind), key
    if os.path.abspath(casebook) in real_casebook_paths():
        return False, "refuse_real_casebook", key
    text = reply.strip()
    min_chars = int(config.get("min_reply_chars", DEFAULT_MIN_REPLY_CHARS))
    if len(text) < min_chars:
        return False, "reply_too_short", key
    if has_conclusion(text):
        return False, "conclusion_present", key
    if not has_task_signal(text):
        return False, "no_task_signal", key
    state = read_state(state_dir, key)
    if not _fresh(state):
        return True, "task_boundary", key
    count = state.get("count") if isinstance(state.get("count"), int) else 0
    cap = int(config.get("max_per_session", DEFAULT_MAX_PER_SESSION))
    if count >= cap:
        return False, "session_cap", key
    cooldown = float(config.get("cooldown_minutes", DEFAULT_COOLDOWN_MINUTES)) * 60
    try:
        elapsed = (now() - datetime.datetime.fromisoformat(state["last_at"])).total_seconds()
    except (KeyError, ValueError):
        elapsed = cooldown + 1
    if elapsed < cooldown:
        return False, "cooldown", key
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if state.get("last_reply_sha") == digest:
        return False, "duplicate_reply", key
    return True, "task_boundary", key


def reminder_text(casebook):
    return (
        "【ai-experience-library 收尾沉淀检查｜自动触发】\n"
        "本轮已到任务结束点。请按 SKILL「B：收尾轻量反思」判断：本次是否出现值得长期保存的"
        "错误、根因或有效方法；是否有旧经验需要修正。\n"
        "- 值得记：先运行 \"{python}\" \"{script}\" probe --casebook \"{book}\" --query \"<经验摘要>\" 查重；"
        "同根因用 append，新根因用 create；脚本返回 ok=true 才算写入。\n"
        "- 不值得记：在最终回复末尾写一句「本次无需沉淀」。\n"
        "- 纯问答、任务未开始、纯排版改写可忽略本提醒。\n"
        "草稿格式与四道门见 {skill}/SKILL.md。只允许写测试库 {book}；"
        "写入失败或被拒绝时必须一行披露原因，不得口头宣称已沉淀。完成判定后直接结束。".format(
            python=sys.executable, script=os.path.join(HERE, "sediment.py"),
            skill=os.path.dirname(HERE), book=casebook)
    )


def log_event(state_dir, event, payload=None, **fields):
    record = {
        "ts": now().isoformat(timespec="seconds"),
        "event": event,
    }
    if isinstance(payload, dict):
        sid = payload.get("session_id")
        record["session"] = hashlib.sha256(str(sid).encode("utf-8")).hexdigest()[:12] \
            if sid else ""
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else ""
        record["cwd_key"] = hashlib.sha256(os.path.abspath(cwd).encode("utf-8")).hexdigest()[:16] \
            if cwd else ""
    record.update(fields)
    try:
        os.makedirs(state_dir, exist_ok=True)
        with io.open(os.path.join(state_dir, "events.jsonl"), "a",
                     encoding="utf-8", newline="\n") as handle:
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
    except OSError as error:
        sys.stderr.write("ai-experience-library: sediment_hook 日志写入失败（{}）\n".format(error))


def usage_reminder(payload, state_dir):
    import usage_feedback
    try:
        config = usage_feedback.load_config()
        if not config:
            log_event(state_dir, "usage_skip", payload, reason="config_missing")
            return None
        if config.get("enabled") is not True:
            log_event(state_dir, "usage_skip", payload, reason="disabled")
            return None
        if payload.get("stop_hook_active") is True:
            return None
        session_id = payload.get("session_id")
        if not isinstance(session_id, str) or not session_id:
            log_event(state_dir, "usage_skip", payload, reason="session_missing")
            return None
        reply = payload.get("last_assistant_message")
        if not isinstance(reply, str) or len(reply.strip()) < DEFAULT_MIN_REPLY_CHARS:
            log_event(state_dir, "usage_skip", payload, reason="reply_too_short")
            return None
        if not has_task_signal(reply):
            log_event(state_dir, "usage_skip", payload, reason="no_task_signal")
            return None
        log_root = usage_feedback.assert_log_root(config.get("log_root"), config)
        pending = [item for item in usage_feedback.pending_records(log_root, session_id)
                   if item.get("detail_read") is not False]
        if not pending:
            log_event(state_dir, "usage_skip", payload, reason="no_unfinished_use")
            return None
        usage_state_dir = os.path.join(state_dir, "usage")
        key = _state_key(payload)
        state = read_state(usage_state_dir, key)
        count = state.get("usage_count") if isinstance(state.get("usage_count"), int) else 0
        cap = int(config.get("max_per_session", 2))
        if count >= cap:
            log_event(state_dir, "usage_skip", payload, reason="session_cap")
            return None
        write_state(usage_state_dir, key, {
            "usage_count": count + 1,
            "last_at": now().isoformat(timespec="seconds"),
        })
        case_ids = "、".join(item["case_id"] for item in pending)
        log_event(state_dir, "usage_block", payload, case_ids=[item["case_id"] for item in pending])
        return (
            "【ai-experience-library 历史经验使用反馈｜自动触发】\n"
            "以下已检索但尚未结束反馈：{case_ids}。请逐条按事实补记，不得为了统计强制采用历史经验。\n"
            "- 完整读过详情：--detail-read true；仅命中或只读摘要不得记 true。\n"
            "- 未读详情：--detail-read false --outcome unknown --finalized；不得记采用或有效。\n"
            "- 判断适用：--applicability applicable；不适用：--applicability not_applicable "
            "--adopted false --outcome not_applicable。\n"
            "- 确实执行并改变行动：--adopted true --action-changed true；未执行不得记 true。\n"
            "- 已验证有效/部分有效/无效：--outcome effective/partially_effective/ineffective，"
            "必须附 ≤240 字 --evidence；尚未验证：--outcome unknown。\n"
            "- 本条已结束：加 --finalized。旧案例可能有问题时加 --needs-review，本阶段不改旧案例正文。\n"
            "记录命令：\"{python}\" \"{script}\" record --casebook <召回注入中的库路径> "
            "--case-id <编号> --session-id {session} --log-root \"{logs}\"。\n"
            "每次只记录真实发生的阶段；脚本 ok=true 才算记录成功。".format(
                python=sys.executable, script=os.path.join(HERE, "usage_feedback.py"),
                session=session_id, logs=log_root, case_ids=case_ids)
        )
    except Exception as error:
        log_event(state_dir, "usage_error", payload, error=type(error).__name__,
                  error_code=getattr(error, "code", "usage_error"))
        return None


def evolution_reminder(payload, state_dir):
    import experience_quality
    try:
        config = experience_quality.load_config()
        if not config:
            log_event(state_dir, "quality_skip", payload, reason="config_missing")
            return None
        if config.get("enabled") is not True:
            log_event(state_dir, "quality_skip", payload, reason="disabled")
            return None
        if payload.get("stop_hook_active") is True:
            return None
        reply = payload.get("last_assistant_message")
        if not isinstance(reply, str) or len(reply.strip()) < DEFAULT_MIN_REPLY_CHARS:
            log_event(state_dir, "quality_skip", payload, reason="reply_too_short")
            return None
        if not has_task_signal(reply):
            log_event(state_dir, "quality_skip", payload, reason="no_task_signal")
            return None
        import recall_hook
        cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else os.getcwd()
        casebook, _source = recall_hook.resolve_casebook(cwd, config)
        if not casebook:
            log_event(state_dir, "quality_skip", payload, reason="casebook_missing")
            return None
        pending = experience_quality.pending_cases(casebook, config)
        if not pending:
            log_event(state_dir, "quality_skip", payload, reason="no_pending_review")
            return None
        quality_state_dir = os.path.join(state_dir, "quality")
        key = _state_key(payload)
        state = read_state(quality_state_dir, key)
        count = state.get("quality_count") if isinstance(state.get("quality_count"), int) else 0
        cap = int(config.get("max_per_session", 1))
        if count >= cap:
            log_event(state_dir, "quality_skip", payload, reason="session_cap")
            return None
        write_state(quality_state_dir, key, {
            "quality_count": count + 1,
            "last_at": now().isoformat(timespec="seconds"),
        })
        case_ids = "、".join(item["case_id"] for item in pending)
        log_event(state_dir, "quality_block", payload, case_ids=[item["case_id"] for item in pending])
        return (
            "【ai-experience-library 经验质量修正｜自动触发】\n"
            "以下已结束反馈需要语义评估：{case_ids}。脚本已自动形成证据观察与可信度，"
            "但不得按反馈数量直接改写经验正文。\n"
            "- 逐条运行 \"{python}\" \"{script}\" review --casebook \"{book}\" --case-id <编号>，"
            "读取案例、反馈证据和 assessment_template。\n"
            "- 由你比较根因、环境、版本和适用条件；部分有效才补充条件/步骤/检查，"
            "矛盾无法区分范围时保留 unresolved，多次独立无效才可评估失效。\n"
            "- 把结构化评估写入会话临时 JSON，运行 \"{python}\" \"{script}\" apply "
            "--casebook \"{book}\" --input <评估.json>；不需要补充时 decision=none。\n"
            "- 生产 Legacy 返回 application=evaluation_only 即安全待启用；不得改真实案例正文。"
            "只有 ok=true 才算评估保存，失败一行披露。完成判定后直接结束。".format(
                python=sys.executable, script=os.path.join(HERE, "experience_quality.py"),
                book=casebook, case_ids=case_ids))
    except Exception as error:
        log_event(state_dir, "quality_error", payload, error=type(error).__name__,
                  error_code=getattr(error, "code", "quality_error"))
        return None


def handle(payload, state_dir, config):
    casebook = resolve_casebook(config)
    should, reason, key = decide(payload, state_dir, config, casebook)
    output = None
    if should:
        reply = payload.get("last_assistant_message").strip()
        state = read_state(state_dir, key)
        count = state.get("count") if isinstance(state.get("count"), int) else 0
        write_state(state_dir, key, {
            "count": count + 1,
            "last_at": now().isoformat(timespec="seconds"),
            "last_reply_sha": hashlib.sha256(reply.encode("utf-8")).hexdigest(),
        })
        log_event(state_dir, "block", payload, reason=reason,
                  casebook_key=hashlib.sha256(os.path.abspath(casebook).encode("utf-8")).hexdigest()[:16],
                  reply_len=len(reply))
        output = {"decision": "block", "reason": reminder_text(casebook)}
    else:
        log_event(state_dir, "skip", payload, reason=reason)
    feedback = usage_reminder(payload, state_dir)
    if feedback:
        if output:
            output["reason"] += "\n\n" + feedback
        else:
            output = {"decision": "block", "reason": feedback}
    evolution = evolution_reminder(payload, state_dir)
    if evolution:
        if output:
            output["reason"] += "\n\n" + evolution
        else:
            output = {"decision": "block", "reason": evolution}
    return output


def main():
    if "--selftest" in sys.argv:
        return selftest()
    try:
        raw = sys.stdin.buffer.read().decode("utf-8")
        payload = json.loads(raw)
        if not isinstance(payload, dict):
            raise ValueError("payload 不是对象")
    except (UnicodeDecodeError, ValueError) as error:
        sys.stderr.write(
            "ai-experience-library: sediment_hook 输入不可用（{}），已放行（fail-open）\n".format(error))
        return 0
    state_dir = os.environ.get("AI_EXP_LIB_SEDIMENT_STATE") or DEFAULT_STATE_DIR
    try:
        config = load_config()
        output = handle(payload, state_dir, config)
    except Exception as error:  # fail-open: never block the user's task
        log_event(state_dir, "error", payload, error=type(error).__name__)
        sys.stderr.write("ai-experience-library: sediment_hook 跳过本次沉淀检查（{}），任务继续\n".format(error))
        return 0
    if output:
        sys.stdout.write(json.dumps(output, ensure_ascii=False) + "\n")
    return 0


def _write_book(root):
    import casebook_model as model
    os.makedirs(os.path.join(root, "cases", "_drafts"))
    os.makedirs(os.path.join(root, "archive"))
    model.write_text(os.path.join(root, "cases", "_drafts", "README.md"),
                     "# _drafts/\n\n当前草稿数：0\n")
    model.write_text(os.path.join(root, "00_index.md"), model.render_index([], "seed", "无"))


def _write_legacy_book(root):
    os.makedirs(os.path.join(root, "cases"))
    with io.open(os.path.join(root, "00_index.md"), "w", encoding="utf-8", newline="\n") as handle:
        handle.write(
            "# CASEBOOK · 00_index\n\n"
            "| 编号 | 形状名 | 信号 | 红线 | 详情 |\n"
            "|---|---|---|---|---|\n"
            "| C-001 | 旧案例 | 旧信号 | 旧红线 | [C-001](cases/C-001_旧案例.md) |\n\n"
            "**对账行**：索引条目数 = 1 = 详情文件数 = 1\n")


def _tree_digest(root):
    digest = hashlib.sha256()
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            digest.update(rel.encode("utf-8"))
            digest.update(b"\0")
            digest.update(hashlib.sha256(open(path, "rb").read()).hexdigest().encode("ascii"))
            digest.update(b"\n")
    return digest.hexdigest()


def selftest():
    failures = []

    def check(condition, label):
        print(("PASS " if condition else "FAIL ") + label)
        if not condition:
            failures.append(label)

    substantive = (
        "已修复配置检查脚本：原脚本读取不存在的字段，导致断言永远为绿。"
        "我先把真实字段缺失的探针跑一遍，确认旧脚本仍然通过；再改成读取真实字段，"
        "并复验缺字段与空值两种情况都返回非零退出码。测试通过。"
    )
    with tempfile.TemporaryDirectory(prefix="sediment-hook-") as temp:
        os.environ["AI_EXP_LIB_USAGE_CONFIG"] = os.path.join(temp, "missing-usage.json")
        os.environ["AI_EXP_LIB_QUALITY_CONFIG"] = os.path.join(temp, "missing-quality.json")
        book = os.path.join(temp, "book")
        legacy = os.path.join(temp, "legacy")
        state_dir = os.path.join(temp, "state")
        _write_book(book)
        _write_legacy_book(legacy)
        before = _tree_digest(book) + "|" + _tree_digest(legacy)
        config = {"enabled": True, "casebook": book, "cooldown_minutes": 0,
                  "max_per_session": 3, "min_reply_chars": 80}

        def payload(reply=substantive, active=False, sid="selftest-session"):
            return {"session_id": sid, "cwd": temp, "hook_event_name": "Stop",
                    "stop_hook_active": active, "last_assistant_message": reply}

        should, reason, _ = decide(payload(), state_dir, config, book)
        check(should and reason == "task_boundary", "实质任务首次触发")
        output = handle(payload(), state_dir, config)
        check(bool(output) and output.get("decision") == "block",
              "输出 decision=block")
        check("本次无需沉淀" in output["reason"] and book in output["reason"],
              "提醒包含价值判断与目标库")
        check(read_state(state_dir, _state_key(payload()))["count"] == 1,
              "状态记录一次触发")
        should, reason, _ = decide(payload(active=True), state_dir, config, book)
        check(not should and reason == "stop_hook_active", "stop_hook_active 放行防循环")
        should, reason, _ = decide(payload(reply=substantive + " 本次无需沉淀"),
                                   state_dir, config, book)
        check(not should and reason == "conclusion_present", "已含沉淀结论不再触发")
        should, reason, _ = decide(payload(reply="已修复。"), state_dir, config, book)
        check(not should and reason == "reply_too_short", "过短回复不触发")
        should, reason, _ = decide(payload(reply="今天天气不错，适合出门散步。" * 20),
                                   state_dir, config, book)
        check(not should and reason == "no_task_signal", "无任务信号不触发")
        should, reason, _ = decide(payload(reply=substantive), state_dir, config, book)
        check(not should and reason == "duplicate_reply", "同一回复不重复触发")
        should, reason, _ = decide(payload(), state_dir, dict(config, enabled=False), book)
        check(not should and reason == "disabled", "禁用时不触发")
        should, reason, _ = decide(payload(), state_dir, config, None)
        check(not should and reason == "no_casebook", "未配置库不触发")
        should, reason, _ = decide(payload(), state_dir, config, legacy)
        check(not should and reason == "casebook_legacy", "legacy 库不触发")
        should, reason, _ = decide(payload(), state_dir, config, os.path.join(temp, "nope"))
        check(not should and reason == "casebook_missing", "缺失库不触发")
        os.environ["AI_EXP_LIB_REAL_CASEBOOK"] = book
        should, reason, _ = decide(payload(), state_dir, config, book)
        os.environ.pop("AI_EXP_LIB_REAL_CASEBOOK", None)
        check(not should and reason == "refuse_real_casebook", "拒绝把真实库当写入目标")

        capped = dict(config, max_per_session=1, cooldown_minutes=0)
        state_dir2 = os.path.join(temp, "state2")
        handle(payload(sid="capped"), state_dir2, capped)
        should, reason, _ = decide(payload(reply=substantive + "补充。", sid="capped"),
                                   state_dir2, capped, book)
        check(not should and reason == "session_cap", "会话上限后停止")

        cooled = dict(config, cooldown_minutes=60)
        state_dir3 = os.path.join(temp, "state3")
        handle(payload(sid="cooled"), state_dir3, cooled)
        should, reason, _ = decide(payload(reply=substantive + "补充。", sid="cooled"),
                                   state_dir3, cooled, book)
        check(not should and reason == "cooldown", "冷却期内不重复触发")

        after = _tree_digest(book) + "|" + _tree_digest(legacy)
        check(before == after, "钩子运行前后案例库逐字节一致")
        log_text = io.open(os.path.join(state_dir, "events.jsonl"),
                           encoding="utf-8").read()
        check("\"event\": \"block\"" in log_text and "selftest-session" not in log_text,
              "事件日志记录判定且不存原始会话号")

        env = dict(os.environ, AI_EXP_LIB_SEDIMENT_CASEBOOK=book,
                   AI_EXP_LIB_SEDIMENT_STATE=os.path.join(temp, "state-pipe"),
                   AI_EXP_LIB_SEDIMENT_CONFIG=os.path.join(temp, "missing.json"))
        good = subprocess.run([sys.executable, os.path.abspath(__file__)],
                              input=json.dumps(payload(sid="pipe-1", reply=substantive * 2)),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, creationflags=CREATE_NO_WINDOW)
        check(good.returncode == 0 and "\"decision\": \"block\"" in good.stdout,
              "管道模式输出阻断决定")
        bad = subprocess.run([sys.executable, os.path.abspath(__file__)], input="{not-json",
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, creationflags=CREATE_NO_WINDOW)
        check(bad.returncode == 0 and not bad.stdout.strip() and "fail-open" in bad.stderr,
              "坏输入放行且不输出决定")
    if failures:
        print("\n{} 项失败".format(len(failures)))
        return 1
    print("\n✓ sediment_hook 自测全绿")
    return 0


if __name__ == "__main__":
    sys.exit(main())
