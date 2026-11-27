#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""recall_hook.py — UserPromptSubmit hook：新会话自动检索历史经验（只读）。

链路：用户提交任务 -> 本 hook 用 prompt 调 search_memory -> 取候选 ->
读取候选详情摘要 -> 以 additionalContext 注入当前对话。

边界：
- 真实案例库只读：只调用 search/parse，不写索引、案例、审批或配置。
- 查询库解析顺序：显式配置（AI_EXP_LIB_CASEBOOK / recall.json 的 casebook）->
  项目向上查找 .ai-casebook -> 测试根下 default 库（AI_EXP_LIB_TEST_ROOT，
  默认 ~/.ai-casebook-test，与 P2 默认写入库一致）-> 真实库（AI_EXP_LIB_REAL_CASEBOOK
  可覆盖，默认 ~/.ai-casebook）。查询库与 P2 写入库不一致时在注入卡提示。
- 只提供候选与必要详情，不替模型判定适用性；不适用不得照搬。
- 失败 fail-open：任何异常都 exit 0，不阻断用户任务，不重试。
- 触发有边界：会话首轮必查；后续仅在新任务信号 + 冷却 + 上限内再查。
- 触发状态与事件日志只写 ~/.ai-exp-lib/recall/，不保存 prompt 正文、查询词或本机路径。

用法：
  python scripts/recall_hook.py --selftest
  hook 模式：从 stdin 读 JSON，向 stdout 写 hookSpecificOutput。
"""
import datetime
import hashlib
import io
import json
import os
import re
import shutil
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
DEFAULT_STATE_DIR = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "recall")
DEFAULT_CONFIG_PATH = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib", "recall.json")
DEFAULT_TEST_ROOT = os.path.join(os.path.expanduser("~"), ".ai-casebook-test")
DEFAULT_SEDIMENT_CONFIG_PATH = os.path.join(os.path.expanduser("~"), "​.ai-exp-lib",
                                            "sediment.json")

MIN_PROMPT_CHARS = 6
DEFAULT_TOP_N = 3
DEFAULT_COOLDOWN_MINUTES = 10
DEFAULT_MAX_PER_SESSION = 3
STATE_TTL_HOURS = 24
QUERY_LIMIT = 600
SIGNAL_SNIPPET = 120

ACK_RE = re.compile(
    r"^(好|好的|行|可以|嗯|谢谢|继续|收到|明白|ok|okay|yes|no)\s*[。.!！?？]*$",
    re.IGNORECASE,
)
DELEGATED_RE = re.compile(
    r"<qoder_delegated_input_sources>.*?</qoder_delegated_input_sources>\s*",
    re.IGNORECASE | re.DOTALL,
)
TASK_SIGNALS = (
    "修复", "报错", "失败", "打不开", "排查", "调试", "部署", "生成",
    "实现", "写一个", "写个", "重构", "优化", "测试", "配置", "安装",
    "迁移", "构建", "异常", "崩溃", "不对", "跑不起来", "问题", "帮我",
    "检查", "校验", "验证", "审查", "看看",
)


class RecallError(Exception):
    pass


def now():
    return datetime.datetime.now()


def load_config(path=None):
    path = path or os.environ.get("AI_EXP_LIB_RECALL_CONFIG") or DEFAULT_CONFIG_PATH
    if not os.path.isfile(path):
        return {}
    try:
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError) as error:
        raise RecallError("无法读取配置 {}：{}".format(path, error))
    if not isinstance(data, dict):
        raise RecallError("配置不是对象：{}".format(path))
    return data


def _has_index(path):
    return os.path.isfile(os.path.join(path, "00_index.md"))


def test_root():
    return os.environ.get("AI_EXP_LIB_TEST_ROOT") or DEFAULT_TEST_ROOT


def real_casebook_path():
    return os.environ.get("AI_EXP_LIB_REAL_CASEBOOK") or os.path.join(
        os.path.expanduser("~"), ".ai-casebook")


def resolve_casebook(cwd, config):
    """返回 (库路径, 来源)；来源供注入卡一致性提示与日志审计。

    顺序：显式配置 -> 项目向上 .ai-casebook -> 测试根 default 库 -> 真实库。
    显式配置存在但无效时返回 (None, None)：配置错误不静默回退到其他库。
    """
    explicit = os.environ.get("AI_EXP_LIB_CASEBOOK") or config.get("casebook")
    if explicit:
        candidate = os.path.abspath(os.path.expanduser(str(explicit)))
        if _has_index(candidate):
            return candidate, "explicit"
        return None, None
    current = os.path.abspath(cwd or os.getcwd())
    for _ in range(6):
        candidate = os.path.join(current, ".ai-casebook")
        if _has_index(candidate):
            return candidate, "project"
        parent = os.path.dirname(current)
        if parent == current:
            break
        current = parent
    test_book = os.path.join(os.path.expanduser(test_root()), "default")
    if _has_index(test_book):
        return test_book, "test-fallback"
    home = os.path.abspath(os.path.expanduser(real_casebook_path()))
    if _has_index(home):
        return home, "legacy-fallback"
    return None, None


def sediment_casebook():
    """读取 P2 写入库配置（与 sediment_hook.resolve_casebook 同规则）；未配置返回 None。"""
    explicit = os.environ.get("AI_EXP_LIB_SEDIMENT_CASEBOOK")
    if isinstance(explicit, str) and explicit.strip():
        return os.path.normcase(os.path.abspath(os.path.expanduser(explicit)))
    path = os.environ.get("AI_EXP_LIB_SEDIMENT_CONFIG") or DEFAULT_SEDIMENT_CONFIG_PATH
    try:
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict):
        return None
    value = data.get("casebook")
    if isinstance(value, str) and value.strip():
        return os.path.normcase(os.path.abspath(os.path.expanduser(value)))
    return None


def mismatch_notice(casebook, source):
    """查询库与 P2 写入库不一致时返回提示行；一致或无法判定返回 None。"""
    if source == "legacy-fallback":
        return ("注意：当前为自动回退查询真实库 {}（只读）；受控写入只发生在测试根下的 v2 库，"
                "新沉淀的经验不在本库——请将 recall.json 的 casebook 指向写入库。".format(casebook))
    if source not in ("explicit", "project", "test-fallback"):
        return None
    try:
        sediment = sediment_casebook()
    except Exception:
        return None
    if not sediment:
        return None
    if os.path.normcase(os.path.abspath(os.path.expanduser(str(casebook)))) == sediment:
        return None
    return ("注意：查询库与 P2 写入库不一致（查询：{}；写入：{}）——"
            "新沉淀的经验可能查不到，请统一 recall.json 与 sediment.json 的 casebook。".format(
                casebook, sediment))


def _state_key(payload):
    session_id = payload.get("session_id")
    if isinstance(session_id, str) and session_id.strip():
        return "s-" + hashlib.sha256(session_id.encode("utf-8")).hexdigest()[:16]
    cwd = payload.get("cwd") if isinstance(payload.get("cwd"), str) else os.getcwd()
    return "c-" + hashlib.sha256(os.path.abspath(cwd).encode("utf-8")).hexdigest()[:16]


def _state_path(state_dir, key):
    return os.path.join(state_dir, key + ".json")


def read_state(state_dir, key):
    path = _state_path(state_dir, key)
    try:
        with io.open(path, encoding="utf-8") as handle:
            data = json.load(handle)
        return data if isinstance(data, dict) else {}
    except (OSError, ValueError):
        return {}


def write_state(state_dir, key, data):
    os.makedirs(state_dir, exist_ok=True)
    path = _state_path(state_dir, key)
    with io.open(path, "w", encoding="utf-8", newline="\n") as handle:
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


def strip_wrappers(text):
    """Remove platform-injected delegation metadata; keep the real task text."""
    return DELEGATED_RE.sub("", text or "").strip()


def decide(prompt, payload, state_dir, config):
    """Return (should_recall, reason, state_key). Pure decision; no search."""
    text = strip_wrappers(prompt)
    key = _state_key(payload)
    if config.get("enabled") is False:
        return False, "disabled", key
    if len(text) < MIN_PROMPT_CHARS:
        return False, "prompt_too_short", key
    if ACK_RE.match(text):
        return False, "acknowledgement", key
    state = read_state(state_dir, key)
    if not _fresh(state):
        return True, "first_prompt", key
    count = state.get("count") if isinstance(state.get("count"), int) else 0
    max_count = int(config.get("max_per_session", DEFAULT_MAX_PER_SESSION))
    if count >= max_count:
        return False, "session_cap", key
    cooldown = float(config.get("cooldown_minutes", DEFAULT_COOLDOWN_MINUTES)) * 60
    try:
        elapsed = (now() - datetime.datetime.fromisoformat(state["last_at"])).total_seconds()
    except (KeyError, ValueError):
        elapsed = cooldown + 1
    if elapsed < cooldown:
        return False, "cooldown", key
    digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
    if state.get("last_prompt_sha") == digest:
        return False, "duplicate_prompt", key
    if not any(signal in text for signal in TASK_SIGNALS):
        return False, "no_task_signal", key
    return True, "new_task", key


def compact_query(prompt):
    text = re.sub(r"\s+", " ", strip_wrappers(prompt))
    return text[:QUERY_LIMIT]


def _snippet(value, limit=SIGNAL_SNIPPET):
    text = re.sub(r"\s+", " ", (value or "").strip())
    return text if len(text) <= limit else text[:limit] + "…"


def read_detail(casebook, rel_path):
    import casebook_model as model
    path = os.path.join(casebook, rel_path.replace("/", os.sep))
    case = model.parse_case_file(path)
    return {
        "signal": _snippet(case.get("signal")),
        "root_cause": _snippet(case.get("root_cause")),
        "redline": _snippet(case.get("redline")),
        "path": os.path.abspath(path),
    }


def recall(casebook, query, top_n=DEFAULT_TOP_N):
    import search_memory
    result = search_memory.search(casebook, query, limit=top_n)
    candidates = result.get("candidates") or []
    enriched = []
    for item in candidates:
        detail = None
        quality_notice = None
        if item.get("path") and not item.get("missing"):
            try:
                detail = read_detail(casebook, item["path"])
            except Exception:
                detail = None
        try:
            import experience_quality
            quality_config = experience_quality.load_config()
            if quality_config:
                context = experience_quality.case_context(casebook, item.get("id"))
                summary = experience_quality.summarize(context, quality_config)
                quality_notice = experience_quality.render_notice(summary)
        except Exception:
            quality_notice = None
        enriched.append({"candidate": item, "detail": detail,
                         "quality_notice": quality_notice})
    return result, enriched


def render_context(casebook, query, enriched, feedback_script=None, notice=None):
    lines = [
        "【ai-experience-library 历史经验自动检索｜只读】库：{}".format(casebook),
        "查询：{}".format(_snippet(query, 160)),
        "候选（仅索引命中，未判定适用性）：",
    ]
    for index, entry in enumerate(enriched, 1):
        item = entry["candidate"]
        lines.append("{}. {} {}（score={}，命中：{}）".format(
            index, item.get("id"), item.get("name"), item.get("score"),
            ",".join(item.get("matched") or []) or "无"))
        detail = entry.get("detail")
        if detail:
            lines.append("   信号：{}".format(detail["signal"]))
            lines.append("   详情：{}".format(detail["path"]))
        else:
            lines.append("   详情：案例文件不可读，勿据此判定")
        q_notice = entry.get("quality_notice")
        if q_notice:
            lines.append("   " + q_notice.replace("\n", "\n   "))
    if notice:
        lines.append(notice)
    lines.append(
        "用法：先打开最相关候选详情，核对 信号/事故/根因/红线/检查 与适用条件；"
        "适用才用于当前任务，不适用不得机械照搬。无合适候选时按正常流程执行，"
        "不必为检索额外造步骤。")
    if feedback_script:
        lines.append(
            "使用反馈已启用：命中不等于采用。完整读详情后才可记 detail_read=true；"
            "实际执行并改变行动才可记 adopted=true/action_changed=true；未验证结果只能 unknown。"
            "可用不含路径的 --environment-key 标识环境；缺少环境键时不得算作多次独立验证。"
            "记录脚本：{}。Stop 收尾提醒会给出本次日志参数。".format(feedback_script))
    return "\n".join(lines)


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
    line = json.dumps(record, ensure_ascii=False)
    try:
        os.makedirs(state_dir, exist_ok=True)
        log_path = os.path.join(state_dir, "events.jsonl")
        with io.open(log_path, "a", encoding="utf-8", newline="\n") as handle:
            handle.write(line + "\n")
    except OSError as error:
        sys.stderr.write("ai-experience-library: recall_hook 日志写入失败（{}）\n".format(error))


def handle(payload, state_dir, config):
    prompt = payload.get("prompt")
    cwd = payload.get("cwd")
    if not isinstance(prompt, str) or not isinstance(cwd, str):
        raise RecallError("prompt/cwd 不是字符串")
    should, reason, key = decide(prompt, payload, state_dir, config)
    if not should:
        log_event(state_dir, "skip", payload, reason=reason)
        return None
    casebook, source = resolve_casebook(cwd, config)
    if not casebook:
        log_event(state_dir, "no_casebook", payload, reason="casebook_not_found")
        return None
    notice = None
    try:
        notice = mismatch_notice(casebook, source)
    except Exception as error:
        log_event(state_dir, "notice_error", payload, error=type(error).__name__)
        notice = None
    query = compact_query(prompt)
    top_n = int(config.get("top_n", DEFAULT_TOP_N))
    result, enriched = recall(casebook, query, top_n=top_n)
    feedback_script = None
    usage_logged = 0
    try:
        import usage_feedback
        usage_config = usage_feedback.load_config()
        if not usage_config:
            log_event(state_dir, "usage_skip", payload, reason="config_missing")
        elif usage_config.get("enabled") is not True:
            log_event(state_dir, "usage_skip", payload, reason="disabled")
        else:
            session_id = payload.get("session_id")
            if not isinstance(session_id, str) or not session_id:
                log_event(state_dir, "usage_skip", payload, reason="session_missing")
            else:
                retrieval_id = hashlib.sha256(
                    (key + "|" + reason + "|" + query).encode("utf-8")).hexdigest()
                for entry in enriched:
                    item = entry["candidate"]
                    usage_feedback.record_retrieved(
                        casebook, item.get("id"), session_id,
                        usage_config.get("log_root"), retrieval_id=retrieval_id,
                        config=usage_config)
                    usage_logged += 1
                if usage_logged:
                    feedback_script = os.path.join(HERE, "usage_feedback.py")
    except Exception as error:
        log_event(state_dir, "usage_log_error", payload, error=type(error).__name__,
                  error_code=getattr(error, "code", "usage_error"))
    if not enriched:
        log_event(state_dir, "no_hit", payload, reason="no_candidates", source=source)
        write_state(state_dir, key, {
            "count": (read_state(state_dir, key).get("count") or 0) + 1,
            "last_at": now().isoformat(timespec="seconds"),
            "last_prompt_sha": hashlib.sha256(strip_wrappers(prompt).encode("utf-8")).hexdigest(),
        })
        return None
    context = render_context(casebook, query, enriched, feedback_script=feedback_script,
                             notice=notice)
    state = read_state(state_dir, key)
    count = state.get("count") if isinstance(state.get("count"), int) else 0
    write_state(state_dir, key, {
        "count": count + 1,
        "last_at": now().isoformat(timespec="seconds"),
        "last_prompt_sha": hashlib.sha256(strip_wrappers(prompt).encode("utf-8")).hexdigest(),
    })
    log_event(state_dir, "recall", payload, reason=reason, query_len=len(query),
              source=source,
              casebook_key=hashlib.sha256(os.path.abspath(casebook).encode("utf-8")).hexdigest()[:16],
              hits=[entry["candidate"].get("id") for entry in enriched],
              usage_logged=usage_logged)
    return {
        "hookSpecificOutput": {
            "hookEventName": "UserPromptSubmit",
            "additionalContext": context,
        }
    }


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
            "ai-experience-library: recall_hook 输入不可用（{}），已放行（fail-open）\n".format(error))
        return 0
    state_dir = os.environ.get("AI_EXP_LIB_STATE_DIR") or DEFAULT_STATE_DIR
    try:
        config = load_config()
        output = handle(payload, state_dir, config)
    except Exception as error:  # fail-open: never block the user's task
        log_event(state_dir, "error", payload, error=type(error).__name__)
        sys.stderr.write("ai-experience-library: recall_hook 跳过本次检索（{}），任务继续\n".format(error))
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
    cases = [
        ("C-001", "读不存在字段的断言永远绿", "断言一直绿，但问题仍发生。", "每个断言能回答什么输入让它红。"),
        ("C-002", "校验挡在写盘之后", "校验报红，但坏文件已经存在。", "校验挡在写盘之前。"),
    ]
    for cid, name, signal, redline in cases:
        model.write_text(
            os.path.join(root, "cases", "{}_{}.md".format(cid, name)),
            "# {} {}\n\n**信号**：{}\n\n**事故**：自测。\n\n**根因**：自测。\n\n"
            "**红线**：{}\n\n*变体*：无\n".format(cid, name, signal, redline))
    model.write_text(os.path.join(root, "00_index.md"), """# CASEBOOK v2 · 00_index

| 编号 | 形状名 | 信号（什么现象=踩了这个坑） | 红线（≤30字级） | 详情 |
|---|---|---|---|---|
| C-001 | 读不存在字段的断言永远绿 | 断言一直绿，但问题仍发生。 | 每个断言能回答什么输入让它红。 | [C-001](cases/C-001_读不存在字段的断言永远绿.md) |
| C-002 | 校验挡在写盘之后 | 校验报红，但坏文件已经存在。 | 校验挡在写盘之前。 | [C-002](cases/C-002_校验挡在写盘之后.md) |

**对账行**：索引条目数 = 2 = 详情文件数（不含 _drafts/）= 2。
**健康行**：当前：X=0 / Y=0 / Z=0
**转链**：无
""")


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

    with tempfile.TemporaryDirectory(prefix="recall-hook-") as temp:
        os.environ["AI_EXP_LIB_USAGE_CONFIG"] = os.path.join(temp, "missing-usage.json")
        os.environ["AI_EXP_LIB_QUALITY_CONFIG"] = os.path.join(temp, "missing-quality.json")
        os.environ["AI_EXP_LIB_SEDIMENT_CONFIG"] = os.path.join(temp, "missing-sediment.json")
        book = os.path.join(temp, "book")
        state_dir = os.path.join(temp, "state")
        _write_book(book)
        before = _tree_digest(book)
        config = {"casebook": book, "cooldown_minutes": 0, "max_per_session": 3, "top_n": 3}

        payload = {"session_id": "selftest-session", "cwd": temp,
                   "prompt": "帮我审一下配置检查脚本，它读字段做判断，一直说全部正常"}
        wrapped = "<qoder_delegated_input_sources>\nmeta\n</qoder_delegated_input_sources>\n\n" + payload["prompt"]
        check(compact_query(wrapped) == payload["prompt"], "剥离委托包装后保留真实任务")
        should, reason, key = decide(payload["prompt"], payload, state_dir, config)
        check(should and reason == "first_prompt", "会话首轮触发")
        output = handle(payload, state_dir, config)
        check(bool(output) and "C-001" in output["hookSpecificOutput"]["additionalContext"],
              "首轮检索注入 C-001 候选")
        check("详情：" in output["hookSpecificOutput"]["additionalContext"],
              "注入候选详情路径")
        context_text = output["hookSpecificOutput"]["additionalContext"]
        check(context_text.count("P5 可信度") == context_text.count("   P5 可信度"),
              "P5 提示仅渲染一次（无变量遮蔽重复）")
        should, reason, _ = decide(payload["prompt"], payload, state_dir, config)
        check(not should, "同 prompt 不重复检索（{}）".format(reason))
        should, reason, _ = decide("好的，谢谢", payload, state_dir, config)
        check(not should, "确认语不触发（{}）".format(reason))
        should, reason, _ = decide("继续", payload, state_dir, config)
        check(reason == "prompt_too_short", "过短输入不触发")
        should, reason, _ = decide("帮我再检查另一个脚本，它校验失败还是写盘了", payload,
                                   state_dir, dict(config, cooldown_minutes=0))
        check(should, "冷却过后新任务再触发")
        capped = dict(config, max_per_session=1)
        handle(payload, state_dir, capped)
        should, reason, _ = decide("帮我修复另一个报错", payload, state_dir, capped)
        check(reason == "session_cap", "达到会话上限后停止")

        recorded = _tree_digest(book)
        check(before == recorded, "自测检索前后测试库一致（只读）")
        log_path = os.path.join(state_dir, "events.jsonl")
        check(os.path.isfile(log_path), "事件日志已写入")
        events = io.open(log_path, encoding="utf-8").read()
        check("\"event\": \"recall\"" in events and "C-001" in events, "日志记录命中编号")
        check("selftest-session" not in events, "日志不存原始 session_id")

        env = dict(os.environ, AI_EXP_LIB_CASEBOOK=book, AI_EXP_LIB_STATE_DIR=state_dir,
                   AI_EXP_LIB_RECALL_CONFIG=os.path.join(temp, "missing.json"))
        good = subprocess.run([sys.executable, os.path.abspath(__file__)],
                              input=json.dumps({"session_id": "pipe-1", "cwd": temp,
                                                "prompt": "帮我审一下配置检查脚本，它读字段做判断，一直说全部正常"}),
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, creationflags=CREATE_NO_WINDOW)
        check(good.returncode == 0 and "hookSpecificOutput" in good.stdout
              and "C-001" in good.stdout, "hook 管道注入 JSON")
        bad = subprocess.run([sys.executable, os.path.abspath(__file__)], input="{not-json",
                              capture_output=True, text=True, encoding="utf-8",
                              errors="replace", env=env, creationflags=CREATE_NO_WINDOW)
        check(bad.returncode == 0 and not bad.stdout.strip() and "fail-open" in bad.stderr,
              "坏输入放行且不注入")
        no_book = subprocess.run([sys.executable, os.path.abspath(__file__)],
                                 input=json.dumps({"session_id": "pipe-2", "cwd": temp,
                                                   "prompt": "帮我修复这个报错"}),
                                 capture_output=True, text=True, encoding="utf-8",
                                 errors="replace",
                                 env=dict(env, AI_EXP_LIB_CASEBOOK=os.path.join(temp, "nope")),
                                 creationflags=CREATE_NO_WINDOW)
        check(no_book.returncode == 0 and not no_book.stdout.strip(),
              "库不可用时不注入也不阻断")
        no_hit = subprocess.run([sys.executable, os.path.abspath(__file__)],
                                input=json.dumps({"session_id": "pipe-3", "cwd": temp,
                                                  "prompt": "今天天气怎么样适合出去玩吗"}),
                                capture_output=True, text=True, encoding="utf-8",
                                errors="replace", env=env, creationflags=CREATE_NO_WINDOW)
        check(no_hit.returncode == 0 and not no_hit.stdout.strip(), "无命中时不注入")

        resolve_root = os.path.join(temp, "resolve")
        os.makedirs(os.path.join(resolve_root, "proj", "sub"))
        legacy_book = os.path.join(resolve_root, "legacy-book")
        _write_book(legacy_book)
        test_book_dir = os.path.join(resolve_root, "test-root")
        test_book = os.path.join(test_book_dir, "default")
        _write_book(test_book)
        cwd = os.path.join(resolve_root, "proj", "sub")
        saved_env = {name: os.environ.get(name)
                     for name in ("AI_EXP_LIB_TEST_ROOT", "AI_EXP_LIB_REAL_CASEBOOK",
                                  "AI_EXP_LIB_SEDIMENT_CONFIG", "AI_EXP_LIB_CASEBOOK")}
        try:
            for name in ("AI_EXP_LIB_TEST_ROOT", "AI_EXP_LIB_REAL_CASEBOOK",
                         "AI_EXP_LIB_SEDIMENT_CONFIG", "AI_EXP_LIB_CASEBOOK"):
                os.environ.pop(name, None)
            os.environ["AI_EXP_LIB_TEST_ROOT"] = test_book_dir
            os.environ["AI_EXP_LIB_REAL_CASEBOOK"] = legacy_book

            casebook, source = resolve_casebook(cwd, {})
            check(source == "test-fallback" and casebook == test_book,
                  "无配置时优先回退测试库 default（{}）".format(source))
            os.rename(test_book, test_book + "-off")
            casebook, source = resolve_casebook(cwd, {})
            check(source == "legacy-fallback" and casebook == legacy_book,
                  "测试库缺失时回退真实库（{}）".format(source))
            os.rename(test_book + "-off", test_book)
            project_book = os.path.join(resolve_root, "proj", ".ai-casebook")
            _write_book(project_book)
            casebook, source = resolve_casebook(cwd, {})
            check(source == "project" and casebook == project_book,
                  "项目内库优先于回退（{}）".format(source))
            casebook, source = resolve_casebook(cwd, {"casebook": os.path.join(resolve_root, "nope")})
            check(casebook is None and source is None, "显式配置无效不静默回退")
            casebook, source = resolve_casebook(cwd, {"casebook": legacy_book})
            check(source == "explicit" and casebook == legacy_book, "显式配置生效")

            sediment_cfg = os.path.join(temp, "sediment.json")
            with io.open(sediment_cfg, "w", encoding="utf-8") as fh:
                fh.write(json.dumps({"casebook": test_book}, ensure_ascii=False))
            os.environ["AI_EXP_LIB_SEDIMENT_CONFIG"] = sediment_cfg
            check(mismatch_notice(test_book, "test-fallback") is None, "查询=写入库时不提示")
            note = mismatch_notice(legacy_book, "explicit")
            check(note is not None and "不一致" in note, "查询库≠写入库时提示不一致")
            note = mismatch_notice(legacy_book, "legacy-fallback")
            check(note is not None and "真实库" in note, "回退真实库时提示新经验不在本库")
            os.environ["AI_EXP_LIB_SEDIMENT_CASEBOOK"] = test_book
            note = mismatch_notice(legacy_book, "explicit")
            check(note is not None and "不一致" in note, "env 指定写入库同样参与比对")
            os.environ.pop("AI_EXP_LIB_SEDIMENT_CASEBOOK", None)
            os.environ["AI_EXP_LIB_SEDIMENT_CONFIG"] = os.path.join(temp, "missing-sediment.json")
            check(mismatch_notice(legacy_book, "explicit") is None, "无写入配置时不误报")
        finally:
            for name, value in saved_env.items():
                if value is None:
                    os.environ.pop(name, None)
                else:
                    os.environ[name] = value
            os.environ["AI_EXP_LIB_SEDIMENT_CONFIG"] = os.path.join(temp, "missing-sediment.json")
    if failures:
        print("\n{} 项失败".format(len(failures)))
        return 1
    print("\n✓ recall_hook 自测全绿")
    return 0


if __name__ == "__main__":
    sys.exit(main())
