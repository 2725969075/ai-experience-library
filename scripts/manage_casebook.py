#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""manage_casebook.py — 草稿计数、命中与自动转正。

用法：
  python scripts/manage_casebook.py create --source <草稿正文> --family <族名> --dedup-checked
  python scripts/manage_casebook.py hit D-xxx --note <日期+一句话>
  python scripts/manage_casebook.py promote D-xxx --reason <审查理由> --dedup-checked
  python scripts/manage_casebook.py discard D-xxx --reason <丢弃理由>
  python scripts/manage_casebook.py status
  python scripts/manage_casebook.py --selftest

新草稿命中次数从 1 开始；第 2 次命中仍为草稿；第 3 次命中自动转正。
所有写操作先预检，再同轮更新详情、索引、草稿区和账目；校验失败自动回滚。
"""
import argparse
import datetime
import os
import re
import subprocess
import sys
import tempfile
from pathlib import Path

sys.dont_write_bytecode = True
os.environ.setdefault("PYTHONDONTWRITEBYTECODE", "1")
from check_skill import find_abs_paths

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
DEFAULT_CASEBOOK = str(Path.home() / ".ai-casebook")
CHECK_SCRIPT = os.path.join(HERE, "check_casebook.py")
INIT_SCRIPT = os.path.join(HERE, "init_casebook.py")
CLOUD_SCRIPT = os.path.join(HERE, "cloud_casebook.py")
DEFAULT_CLOUD_CONFIG = str(Path.home() / ".ai-dev-gate" / "cloud.json")
CHECK_TIMEOUT = 60
BACKUP_TIMEOUT = 300
TODAY = datetime.date.today().isoformat()


class CasebookError(Exception):
    pass


def read_text(path):
    return Path(path).read_text(encoding="utf-8")


def write_text(path, text):
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(text)


class Transaction:
    def __init__(self):
        self.original = {}
        self.final = {}

    def set_text(self, path, text):
        key = os.path.abspath(path)
        if key not in self.original:
            self.original[key] = Path(key).read_bytes() if os.path.exists(key) else None
        self.final[key] = text.encode("utf-8")

    def delete(self, path):
        key = os.path.abspath(path)
        if key not in self.original:
            self.original[key] = Path(key).read_bytes() if os.path.exists(key) else None
        self.final[key] = None

    def commit(self):
        temps = []
        try:
            for key, data in self.final.items():
                path = Path(key)
                if data is None:
                    if path.exists():
                        path.unlink()
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                temp = path.with_name(path.name + ".tmp")
                temps.append(temp)
                temp.write_bytes(data)
                os.replace(temp, path)
        except Exception:
            for temp in temps:
                if temp.exists():
                    temp.unlink()
            self.rollback()
            raise

    def rollback(self):
        for key, data in self.original.items():
            path = Path(key)
            if data is None:
                if path.exists():
                    path.unlink()
            else:
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(data)


def get_meta(text, key):
    match = re.search(rf"^> {re.escape(key)}：([^\n]*)$", text, re.M)
    return match.group(1).strip() if match else None


def set_meta(text, key, value):
    lines = text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith(f"> {key}："):
            lines[index] = f"> {key}：{value}"
            return "\n".join(lines) + "\n"
    insert_at = 1 if lines else 0
    while insert_at < len(lines) and lines[insert_at].startswith("> "):
        insert_at += 1
    lines.insert(insert_at, f"> {key}：{value}")
    return "\n".join(lines) + "\n"


def parse_case(text):
    title = re.search(r"(?m)^#\s+(.+)$", text)
    if not title:
        raise CasebookError("案例缺少一级标题")
    raw = title.group(1).strip()
    identified = re.match(r"([CD]-\d+)\s+(.+)", raw)
    if identified:
        case_id, shape = identified.groups()
    else:
        case_id, shape = None, raw
    fields = {}
    for label in ("信号", "事故", "根因", "红线", "检查"):
        match = re.search(rf"^\*\*{label}\*\*[：:]\s*(.+)$", text, re.M)
        fields[label] = match.group(1).strip() if match else None
    hits_text = get_meta(text, "命中次数")
    try:
        hits = int(hits_text) if hits_text is not None else None
    except ValueError:
        raise CasebookError("命中次数不是整数")
    return {
        "id": case_id,
        "shape": shape.strip(),
        "family": get_meta(text, "家族"),
        "hits": hits,
        "status": get_meta(text, "状态"),
        "fields": fields,
        "has_variants": bool(re.search(r"(?m)^\*变体\*", text)),
    }


def validate_case(text, expected_id=None, expected_status=None, allow_threshold=False):
    case = parse_case(text)
    if not case["shape"]:
        raise CasebookError("形状名为空")
    if expected_id and case["id"] != expected_id:
        raise CasebookError(f"标题编号应为 {expected_id}，实际为 {case['id']}")
    if expected_status and case["status"] not in (None, expected_status):
        raise CasebookError(f"状态应为 {expected_status}，实际为 {case['status']}")
    for label, value in case["fields"].items():
        if not value:
            raise CasebookError(f"案例缺少非空字段：{label}")
    if len(case["fields"]["红线"]) > 30:
        raise CasebookError("红线超过 30 字，自动转正拒绝写入")
    if not case["has_variants"]:
        raise CasebookError("案例缺少 *变体* 小节")
    meta_values = (case["family"], case["hits"], case["status"])
    if expected_status == "草稿" and any(value is not None for value in meta_values) and not all(
            value is not None for value in meta_values):
        raise CasebookError("受管草稿必须同时有家族、命中次数和状态元数据")
    if expected_status == "正式" and (case["family"] is None or case["status"] is None):
        raise CasebookError("正式案例必须同时有家族和状态元数据")
    if case["hits"] is not None and case["hits"] < 1:
        raise CasebookError("命中次数必须从 1 开始")
    if expected_status == "草稿" and case["hits"] is not None and case["hits"] >= 3 and not allow_threshold:
        raise CasebookError("草稿命中次数已达到 3，但尚未转正")
    # 与云端隐私扫描同一口径（含正斜杠盘符、URL 不误报），避免本地放行、云端永久 pending。
    if find_abs_paths(text):
        raise CasebookError("案例含机器绝对路径，拒绝写入")
    return case


def normalize_shape(shape):
    return re.sub(r"[\s\-_·:：]+", "", shape).casefold()


def replace_id(text, old_id, new_id):
    # 词边界替换：裸 .replace 会把 D-1000 里的 D-100 前缀改坏。
    return re.sub(rf"(?<![A-Za-z0-9]){re.escape(old_id)}(?!\d)", new_id, text)


def case_files(base, prefix):
    folder = Path(base, "cases") if prefix == "C" else Path(base, "cases", "_drafts")
    return sorted(folder.glob(f"{prefix}-*.md"))


def find_draft(base, draft_id):
    if not re.fullmatch(r"D-\d+", draft_id):
        raise CasebookError(f"非法草稿编号：{draft_id}")
    matches = [path for path in case_files(base, "D")
               if path.name.startswith(draft_id + "_") or path.stem == draft_id]
    if len(matches) != 1:
        raise CasebookError(f"草稿不存在或编号重复：{draft_id}")
    return matches[0]


def next_id(base, prefix, index_text):
    numbers = []
    for path in case_files(base, prefix):
        match = re.match(rf"{prefix}-(\d+)", path.name)
        if match:
            numbers.append(int(match.group(1)))
    numbers.extend(int(value) for value in re.findall(rf"{prefix}-(\d+)", index_text))
    return f"{prefix}-{max(numbers, default=0) + 1:03d}"


def read_health(index_text):
    match = re.search(r"当前[：:]\s*X\s*=\s*(\d+)\s*/\s*Y\s*=\s*(\d+)\s*/\s*Z\s*=\s*(\d+)", index_text)
    if not match:
        raise CasebookError("索引缺少合法健康行")
    return tuple(map(int, match.groups()))


def set_health(index_text, x, y, z):
    updated, count = re.subn(
        r"当前[：:]\s*X\s*=\s*\d+\s*/\s*Y\s*=\s*\d+\s*/\s*Z\s*=\s*\d+",
        f"当前：X={x} / Y={y} / Z={z}", index_text, count=1)
    if count != 1:
        raise CasebookError("健康行更新失败")
    return updated


def set_ledger(index_text, count, note):
    lines = index_text.splitlines()
    for index, line in enumerate(lines):
        if line.startswith("**对账行**"):
            # 追加式保留「此前…」历史链：整行替换会静默抹掉审计轨迹。
            history = ""
            marker = "最后核对："
            pos = line.find(marker)
            if pos != -1:
                candidate = line[pos + len(marker):].strip()
                candidate = re.sub(r"\s*YYYY-MM-DD（空库）\s*$", "", candidate).strip()
                # 只保留真实日期开头的历史；种子占位（如 YYYY-MM-DD）不算历史。
                if re.match(r"\d{4}-\d{2}-\d{2}", candidate):
                    history = candidate
            tail = f"此前 {history}" if history else ""
            lines[index] = (f"**对账行**：索引条目数 = {count} = 详情文件数（不含 _drafts/）= {count}。"
                            f"最后核对：{TODAY}（{note}）{tail}")
            return "\n".join(lines) + "\n"
    raise CasebookError("索引缺少对账行")


def append_chain(index_text, draft_id, case_id, date, mode):
    lines = index_text.splitlines()
    entry = f"{draft_id}→{case_id}（{date}，{mode}）"
    for index, line in enumerate(lines):
        if line.startswith("**转正链**"):
            if re.search(rf"{re.escape(draft_id)}\s*→\s*{re.escape(case_id)}", line):
                return "\n".join(lines) + "\n"
            if "：无" in line:
                lines[index] = f"**转正链**：{entry}"
            else:
                lines[index] = line.rstrip() + f"；{entry}"
            return "\n".join(lines) + "\n"
    raise CasebookError("索引缺少转正链")


def escape_cell(value):
    return re.sub(r"\s+", " ", value).replace("|", "\\|").strip()


def insert_index_row(index_text, family, case_id, shape, signal, redline, detail_name):
    if not family or "\n" in family:
        raise CasebookError("家族名不能为空或包含换行")
    lines = index_text.splitlines()
    heading = f"## {family}"
    if heading not in lines:
        footer = next((i for i, line in enumerate(lines) if line.startswith("**对账行**")), None)
        if footer is None:
            raise CasebookError("索引缺少账目页脚")
        separator = footer - 1 if footer > 0 and lines[footer - 1] == "---" else footer
        block = [
            heading,
            "",
            "| 编号 | 形状名 | 信号（什么现象=踩了这个坑） | 红线（≤30字级） | 详情 |",
            "|---|---|---|---|---|",
            f"| {case_id} | {escape_cell(shape)} | {escape_cell(signal)} | {escape_cell(redline)} | [{case_id}](cases/{detail_name}) |",
            "",
        ]
        lines[separator:separator] = block
        return "\n".join(lines) + "\n"
    start = lines.index(heading)
    end = next((i for i in range(start + 1, len(lines))
                if lines[i].startswith("## ") or lines[i] == "---"), len(lines))
    table_rows = [i for i in range(start + 1, end) if lines[i].startswith("|")]
    if not table_rows:
        raise CasebookError(f"家族Section缺少索引表格：{family}")
    row = (f"| {case_id} | {escape_cell(shape)} | {escape_cell(signal)} | "
           f"{escape_cell(redline)} | [{case_id}](cases/{detail_name}) |")
    lines.insert(table_rows[-1] + 1, row)
    return "\n".join(lines) + "\n"


def safe_name(value):
    cleaned = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", value)
    cleaned = re.sub(r"\s+", "_", cleaned).strip(" ._")
    return cleaned[:80] or "未命名"


def update_draft_count(base, count):
    path = Path(base, "cases", "_drafts", "README.md")
    text = read_text(path)
    updated, replacements = re.subn(r"当前草稿数[：:]\s*\d+", f"当前草稿数：{count}", text, count=1)
    if replacements == 0:
        updated = text.rstrip() + f"\n\n当前草稿数：{count}\n"
    return path, updated


def append_variant(text, note, hits):
    lines = text.splitlines()
    index = next((i for i, line in enumerate(lines) if line.startswith("*变体*")), None)
    if index is None:
        raise CasebookError("案例缺少 *变体* 小节")
    entry = f"- {TODAY}：{note}（命中 {hits}/3）"
    if re.match(r"^\*变体\*[：:]\s*无\s*$", lines[index]):
        lines[index] = "*变体*："
        lines.insert(index + 1, entry)
    else:
        lines.insert(index + 1, entry)
    return "\n".join(lines) + "\n"


def ensure_no_duplicate_shape(base, shape, exclude=None):
    normalized = normalize_shape(shape)
    for path in case_files(base, "C") + case_files(base, "D"):
        if exclude and os.path.abspath(path) == os.path.abspath(exclude):
            continue
        case = parse_case(read_text(path))
        if normalize_shape(case["shape"]) == normalized:
            raise CasebookError(f"发现同形状条目：{path.name}；请归并变体，不要建双编号")


def commit_and_check(transaction, base, quiet=False):
    transaction.commit()
    try:
        result = subprocess.run(
            [sys.executable, CHECK_SCRIPT, "--casebook", base],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=CHECK_TIMEOUT)
    except subprocess.TimeoutExpired:
        transaction.rollback()
        raise CasebookError(f"账目校验超时（{CHECK_TIMEOUT} 秒），所有写操作已回滚")
    if result.returncode != 0:
        transaction.rollback()
        print(result.stdout, end="")
        raise CasebookError("账目校验失败，所有写操作已回滚")
    if quiet:
        print("PASS 账目校验")
    else:
        print(result.stdout, end="")


def create_case(base, source, family, dedup_checked, short_name=None, quiet=False):
    if not dedup_checked:
        raise CasebookError("create 必须带 --dedup-checked，先查正式索引和草稿区")
    source_path = Path(source)
    if not source_path.is_file():
        raise CasebookError(f"草稿正文不存在：{source}")
    text = read_text(source_path)
    if any(get_meta(text, key) is not None for key in ("家族", "命中次数", "状态")):
        raise CasebookError("源正文已含计数元数据；不要重复 create")
    case = validate_case(text)
    ensure_no_duplicate_shape(base, case["shape"])
    index_path = Path(base, "00_index.md")
    index_text = read_text(index_path)
    draft_id = next_id(base, "D", index_text)
    text = re.sub(r"(?m)^#\s+.+$", f"# {draft_id} {case['shape']}", text, count=1)
    text = set_meta(text, "家族", family)
    text = set_meta(text, "命中次数", "1")
    text = set_meta(text, "状态", "草稿")
    text = set_meta(text, "创建日期", TODAY)
    validate_case(text, expected_id=draft_id, expected_status="草稿")
    name = safe_name(short_name or case["shape"])
    draft_path = Path(base, "cases", "_drafts", f"{draft_id}_{name}.md")
    if draft_path.exists():
        raise CasebookError(f"目标草稿已存在：{draft_path.name}")
    x, y, z = read_health(index_text)
    index_text = set_health(index_text, x + 1, y + 1, z)
    index_text = set_ledger(index_text, len(case_files(base, "C")), f"新建 {draft_id}，命中 1/3")
    readme_path, readme_text = update_draft_count(base, len(case_files(base, "D")) + 1)
    transaction = Transaction()
    transaction.set_text(draft_path, text)
    transaction.set_text(index_path, index_text)
    transaction.set_text(readme_path, readme_text)
    commit_and_check(transaction, base, quiet)
    print(f"CREATED {draft_id} hits=1 path={draft_path}")
    return draft_id


def prepare_promotion(base, draft_id, reason, dedup_checked, automatic=False,
                      family_override=None, override_text=None, x_delta=0):
    draft_path = find_draft(base, draft_id)
    text = override_text if override_text is not None else read_text(draft_path)
    has_title_id = bool(re.search(r"(?m)^#\s+D-\d+\s+", text))
    if automatic and not has_title_id:
        raise CasebookError("自动转正要求草稿标题带 D- 编号")
    case = validate_case(text, expected_id=draft_id if has_title_id else None,
                         expected_status="草稿", allow_threshold=automatic)
    if automatic:
        if case["hits"] != 3:
            raise CasebookError(f"自动转正要求命中次数=3，实际={case['hits']}")
    elif not dedup_checked:
        raise CasebookError("人工转正必须带 --dedup-checked")
    if not reason.strip():
        raise CasebookError("转正理由不能为空")
    family = family_override or case["family"]
    if not family:
        raise CasebookError("旧草稿缺少家族元数据；人工转正时用 --family 补充")
    ensure_no_duplicate_shape(base, case["shape"], exclude=draft_path)
    index_path = Path(base, "00_index.md")
    index_text = read_text(index_path)
    case_id = next_id(base, "C", index_text)
    formal = re.sub(r"(?m)^#\s+.+$", f"# {case_id} {case['shape']}", text, count=1)
    formal = set_meta(formal, "家族", family)
    formal = set_meta(formal, "状态", "正式")
    formal = set_meta(formal, "转正日期", TODAY)
    formal = set_meta(formal, "转正方式", "自动 3/3" if automatic else "人工")
    formal = replace_id(formal, draft_id, case_id)
    formal_case = validate_case(formal, expected_id=case_id, expected_status="正式")
    name = draft_path.stem.split("_", 1)[1] if "_" in draft_path.stem else safe_name(case["shape"])
    formal_path = Path(base, "cases", f"{case_id}_{name}.md")
    if formal_path.exists():
        raise CasebookError(f"正式案例已存在：{formal_path.name}")
    x, y, z = read_health(index_text)
    index_text = insert_index_row(index_text, family, case_id, case["shape"],
                                  case["fields"]["信号"], case["fields"]["红线"],
                                  formal_path.name)
    index_text = set_health(index_text, x + x_delta, y, z + 1)
    mode = "自动 3/3" if automatic else "人工"
    index_text = set_ledger(index_text, len(case_files(base, "C")) + 1,
                            f"{draft_id}→{case_id}，{mode}：{reason}")
    index_text = append_chain(index_text, draft_id, case_id, TODAY, mode)
    readme_path, readme_text = update_draft_count(base, len(case_files(base, "D")) - 1)
    transaction = Transaction()
    transaction.set_text(formal_path, formal)
    transaction.delete(draft_path)
    transaction.set_text(index_path, index_text)
    transaction.set_text(readme_path, readme_text)
    for path in case_files(base, "C") + case_files(base, "D"):
        if os.path.abspath(path) == os.path.abspath(draft_path):
            continue
        original = read_text(path)
        updated = replace_id(original, draft_id, case_id)
        if updated != original:
            transaction.set_text(path, updated)
    playbooks = Path(base, "playbooks")
    if playbooks.is_dir():
        for path in playbooks.rglob("*.md"):
            original = read_text(path)
            updated = replace_id(original, draft_id, case_id)
            if updated != original:
                transaction.set_text(path, updated)
    return transaction, {
        "draft_id": draft_id,
        "case_id": case_id,
        "path": str(formal_path),
        "mode": mode,
        "reason": reason,
    }


def hit_case(base, draft_id, note, quiet=False):
    # 变体条目是单行格式：多行 note 会拆行，让判重正则失配并被重复计数（F-12-05）。
    note = " ".join(note.split())
    if not note:
        raise CasebookError("hit 必须带非空 --note，不能凭空增加次数")
    draft_path = find_draft(base, draft_id)
    text = read_text(draft_path)
    case = validate_case(text, expected_id=draft_id, expected_status="草稿")
    if case["hits"] is None:
        raise CasebookError("旧草稿没有命中计数；不得猜历史次数，请人工 promote 或补齐受管元数据")
    # 精确比对受管变体条目的说明部分；裸子串会把「复发」误判成「第一次复发」的重复。
    existing_notes = re.findall(r"(?m)^-\s+\d{4}-\d{2}-\d{2}：(.*?)（命中 \d+/3）\s*$", text)
    if any(note == existing.strip() for existing in existing_notes):
        raise CasebookError("相同变体说明已存在，拒绝重复计数")
    hits = case["hits"] + 1
    text = set_meta(text, "命中次数", str(hits))
    text = append_variant(text, note, hits)
    index_path = Path(base, "00_index.md")
    index_text = read_text(index_path)
    x, y, z = read_health(index_text)
    index_text = set_health(index_text, x + 1, y, z)
    if hits < 3:
        validate_case(text, expected_id=draft_id, expected_status="草稿")
        index_text = set_ledger(index_text, len(case_files(base, "C")),
                                f"{draft_id} 命中 {hits}/3")
        transaction = Transaction()
        transaction.set_text(draft_path, text)
        transaction.set_text(index_path, index_text)
        commit_and_check(transaction, base, quiet)
        print(f"HIT {draft_id} hits={hits} status=draft")
        return
    transaction, info = prepare_promotion(
        base, draft_id, f"第 3 次命中：{note}", True, automatic=True,
        override_text=text, x_delta=1)
    commit_and_check(transaction, base, quiet)
    print(f"AUTO-PROMOTED {info['draft_id']} -> {info['case_id']} hits=3 path={info['path']}")


def promote_case(base, draft_id, reason, dedup_checked, family=None, quiet=False):
    transaction, info = prepare_promotion(
        base, draft_id, reason, dedup_checked, family_override=family)
    commit_and_check(transaction, base, quiet)
    print(f"PROMOTED {info['draft_id']} -> {info['case_id']} mode={info['mode']} path={info['path']}")


def discard_case(base, draft_id, reason, quiet=False):
    if not reason.strip():
        raise CasebookError("discard 必须带非空 --reason")
    draft_path = find_draft(base, draft_id)
    index_path = Path(base, "00_index.md")
    index_text = read_text(index_path)
    x, y, z = read_health(index_text)
    index_text = set_health(index_text, x, y - 1, z)
    index_text = set_ledger(index_text, len(case_files(base, "C")),
                            f"丢弃 {draft_id}：{reason}，Y 回退 1")
    readme_path, readme_text = update_draft_count(base, len(case_files(base, "D")) - 1)
    transaction = Transaction()
    transaction.delete(draft_path)
    transaction.set_text(index_path, index_text)
    transaction.set_text(readme_path, readme_text)
    commit_and_check(transaction, base, quiet)
    print(f"DISCARDED {draft_id}；健康行 Y 回退 1")


def show_status(base):
    index_text = read_text(Path(base, "00_index.md"))
    x, y, z = read_health(index_text)
    print(f"正式案例={len(case_files(base, 'C'))} 草稿={len(case_files(base, 'D'))} X={x} Y={y} Z={z}")
    for path in case_files(base, "D"):
        case = parse_case(read_text(path))
        hits = case["hits"] if case["hits"] is not None else "未记录"
        print(f"{path.stem.split('_')[0]} hits={hits} shape={case['shape']}")


def run_cli(arguments, expected=0):
    arguments = list(arguments)
    if "--no-cloud" not in arguments:
        arguments.append("--no-cloud")
    result = subprocess.run(
        [sys.executable, os.path.abspath(__file__)] + arguments,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", timeout=120)
    if result.returncode != expected:
        print(result.stdout, end="")
        raise AssertionError(f"命令退出码应为 {expected}，实际 {result.returncode}: {arguments}")
    return result.stdout


def new_temp_casebook(root):
    target = os.path.join(root, "book-" + str(len(list(Path(root).iterdir())) + 1))
    result = subprocess.run(
        [sys.executable, INIT_SCRIPT, "--target", target],
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
        text=True, encoding="utf-8", errors="replace", timeout=60)
    if result.returncode != 0:
        raise AssertionError(result.stdout)
    return target


def source_text(shape, redline="先验证再宣称"):
    return f"""# {shape}

**信号**：出现可复现的测试信号。

**事故**：临时自测构造的真实路径与关键证据。

**根因**：把未验证状态误当成已验证。

**红线**：{redline}

**检查**：运行独立断言并核对退出码与输出。

*变体*：无
"""


def selftest():
    passed = 0
    total = 37

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print(f"PASS {label}")

    ledger_in = ("**对账行**：索引条目数 = 0 = 详情文件数（不含 _drafts/）= 0。"
                 "最后核对：2026-01-01（旧记录）\n")
    ledger_out = set_ledger(ledger_in, 0, "新记录")
    check("此前 2026-01-01（旧记录）" in ledger_out and "（新记录）" in ledger_out,
          "对账行更新保留历史链（追加而非替换）")

    path_body = source_text("路径口径") + "\n证据在 D:" + "/tools/case.md\n"
    try:
        validate_case(path_body)
        raise AssertionError("正斜杠盘符路径被本地放行")
    except CasebookError:
        pass
    validate_case(source_text("路径口径") + "\n参见 https://example.com/home/x\n")
    check(True, "本地路径口径与云端一致（正斜杠盘符拒绝，URL 不误拒）")

    with tempfile.TemporaryDirectory(prefix="ai-dev-gate-selftest-") as temp:
        base = new_temp_casebook(temp)
        source = Path(temp, "incident.md")
        source.write_text(source_text("测试自动转正"), encoding="utf-8")
        common = ["--casebook", base]
        run_cli(["create", "--source", str(source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + common)
        draft = Path(base, "cases", "_drafts", "D-001_测试自动转正.md")
        check("命中次数：1" in read_text(draft), "新草稿计数为 1")
        run_cli(["hit", "D-001", "--note", "第一次复发", "--quiet"] + common)
        check("命中次数：2" in read_text(draft) and not case_files(base, "C"),
              "第二次命中仍保持草稿")
        run_cli(["hit", "D-001", "--note", "第二次复发", "--quiet"] + common)
        formal = Path(base, "cases", "C-001_测试自动转正.md")
        index = read_text(Path(base, "00_index.md"))
        check(formal.exists() and not draft.exists(), "第三次命中自动撤稿并建正式案例")
        check("D-001→C-001" in index and "X=3 / Y=1 / Z=1" in index,
              "自动转正更新转正链与健康行")
        run_cli(["hit", "D-001", "--note", "重复调用", "--quiet"] + common, expected=1)
        check(True, "已转正草稿不能再次命中")

        discard_source = Path(temp, "discard.md")
        discard_source.write_text(source_text("测试丢弃"), encoding="utf-8")
        run_cli(["create", "--source", str(discard_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + common)
        run_cli(["discard", "D-002", "--reason", "自测换题", "--quiet"] + common)
        manual_source = Path(temp, "manual.md")
        manual_source.write_text(source_text("测试人工转正"), encoding="utf-8")
        run_cli(["create", "--source", str(manual_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + common)
        run_cli(["promote", "D-003", "--reason", "审查通过", "--dedup-checked", "--quiet"] + common)
        check(Path(base, "cases", "C-002_测试人工转正.md").exists(),
              "不足三次可由人工转正")
        run_cli(["create", "--source", str(manual_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + common, expected=1)
        check(True, "同形状正式案例阻止重复建稿")

        empty_source = Path(temp, "empty-note.md")
        empty_source.write_text(source_text("测试空说明"), encoding="utf-8")
        run_cli(["create", "--source", str(empty_source), "--family", "§T 自测",
                 "--quiet"] + common, expected=1)
        check(True, "未确认查重时拒绝建稿")
        run_cli(["create", "--source", str(empty_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + common)
        before = read_text(Path(base, "cases", "_drafts", "D-004_测试空说明.md"))
        run_cli(["hit", "D-004", "--note", "", "--quiet"] + common, expected=1)
        check(before == read_text(Path(base, "cases", "_drafts", "D-004_测试空说明.md")),
              "空变体说明不增加次数")

        multi_note = "多行第一句\n多行第二句"
        run_cli(["hit", "D-004", "--note", multi_note, "--quiet"] + common)
        draft4 = Path(base, "cases", "_drafts", "D-004_测试空说明.md")
        before4 = read_text(draft4)
        normalized = "多行第一句 多行第二句" in before4 and "命中次数：2" in before4
        run_cli(["hit", "D-004", "--note", multi_note, "--quiet"] + common, expected=1)
        check(normalized and before4 == read_text(draft4),
              "多行相同说明归一化为单行后仍拒绝重复计数")
        # 前缀相同但不是同一条说明：必须计为新命中，不能被判重逻辑吞掉。
        run_cli(["hit", "D-004", "--note", "多行第一句", "--quiet"] + common)
        check(Path(base, "cases", "C-003_测试空说明.md").exists(),
              "不同说明不误并（第 3 次命中正常转正）")
        check(next_id(base, "D", "参考编号 D-010") == "D-011"
              and next_id(base, "C", "参考编号 C-020") == "C-021",
              "编号分配避开索引中出现过的号（不复用）")

        bad = Path(temp, "bad.md")
        bad.write_text(source_text("测试缺字段").replace("**检查**：运行独立断言并核对退出码与输出。\n", ""),
                       encoding="utf-8")
        run_cli(["create", "--source", str(bad), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + common, expected=1)
        check(True, "缺检查字段拒绝建稿")
        bad.write_text(source_text("测试长红线", "一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十一二三四五六七八九十"), encoding="utf-8")
        run_cli(["create", "--source", str(bad), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + common, expected=1)
        check(True, "超长红线拒绝建稿")

        legacy_base = new_temp_casebook(temp)
        legacy = Path(legacy_base, "cases", "_drafts", "D-001_旧草稿.md")
        legacy.write_text(source_text("旧草稿人工转正"), encoding="utf-8")
        legacy_index = read_text(Path(legacy_base, "00_index.md"))
        legacy_index = set_health(legacy_index, 1, 1, 0)
        write_text(Path(legacy_base, "00_index.md"), legacy_index)
        legacy_readme = Path(legacy_base, "cases", "_drafts", "README.md")
        write_text(legacy_readme, re.sub(r"当前草稿数：\d+", "当前草稿数：1", read_text(legacy_readme)))
        run_cli(["promote", "D-001", "--family", "§T 自测", "--reason", "历史审查补齐",
                 "--dedup-checked", "--quiet", "--casebook", legacy_base])
        check(Path(legacy_base, "cases", "C-001_旧草稿.md").exists(),
              "旧草稿可人工转正且不伪造命中次数")

        def snapshot_tree(root):
            return {
                str(path.relative_to(root)): path.read_bytes()
                for path in Path(root).rglob("*") if path.is_file()
            }

        ref_base = new_temp_casebook(temp)
        ref_source = Path(temp, "ref.md")
        ref_source.write_text(source_text("测试短名与引用"), encoding="utf-8")
        ref_common = ["--casebook", ref_base]
        run_cli(["create", "--source", str(ref_source), "--family", "§T 自测",
                 "--short-name", "自定义短名", "--dedup-checked", "--quiet"] + ref_common)
        ref_draft = Path(ref_base, "cases", "_drafts", "D-001_自定义短名.md")
        check(ref_draft.exists(), "自定义短名用于草稿文件名")

        other_source = Path(temp, "other-ref.md")
        other_source.write_text(
            source_text("测试引用更新").replace(
                "临时自测构造的真实路径与关键证据。", "引用 D-001 的检查动作。"),
            encoding="utf-8")
        run_cli(["create", "--source", str(other_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + ref_common)
        playbooks = Path(ref_base, "playbooks")
        (playbooks / "test").mkdir(parents=True)
        write_text(playbooks / "00_playbooks_index.md",
                   "| 项目名 | 适用范围 | 内容概要 | 关联案例 | 手册 |\n"
                   "|---|---|---|---|---|\n"
                   "| test | 自测 | 引用更新 | D-001 | [手册](test/manual.md) |\n")
        write_text(playbooks / "test" / "manual.md",
                   "# test 操作手册\n\n> 关联案例：D-001\n\n## 1. 对象与边界\n仅自测。\n")
        run_cli(["hit", "D-001", "--note", "引用场景一", "--quiet"] + ref_common)
        run_cli(["hit", "D-001", "--note", "引用场景二", "--quiet"] + ref_common)
        ref_formal = Path(ref_base, "cases", "C-001_自定义短名.md")
        ref_index = read_text(Path(ref_base, "00_index.md"))
        check(ref_formal.exists() and "cases/C-001_自定义短名.md" in ref_index,
              "自定义短名索引链接与正式文件名一致")
        check("C-001" in read_text(Path(ref_base, "cases", "_drafts", "D-002_测试引用更新.md"))
              and "C-001" in read_text(playbooks / "test" / "manual.md")
              and "D-001→C-001" in ref_index,
              "自动转正更新其他案例和手册引用并保留转正链")

        recycle_source = Path(temp, "recycle.md")
        recycle_source.write_text(source_text("测试编号回收"), encoding="utf-8")
        run_cli(["create", "--source", str(recycle_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + ref_common)
        run_cli(["discard", "D-003", "--reason", "自测丢弃", "--quiet"] + ref_common)
        recycle_source.write_text(source_text("测试新编号"), encoding="utf-8")
        run_cli(["create", "--source", str(recycle_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + ref_common)
        check(Path(ref_base, "cases", "_drafts", "D-004_测试新编号.md").exists(),
              "丢弃后不复用草稿编号")
        run_cli(["promote", "D-002", "--reason", "自测人工转正", "--dedup-checked",
                 "--quiet"] + ref_common)
        check(Path(ref_base, "cases", "C-002_测试引用更新.md").exists(),
              "自动转正后不复用正式编号")

        duplicate_base = new_temp_casebook(temp)
        duplicate_source = Path(temp, "duplicate.md")
        duplicate_source.write_text(source_text("测试重复形状"), encoding="utf-8")
        duplicate_common = ["--casebook", duplicate_base]
        run_cli(["create", "--source", str(duplicate_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + duplicate_common)
        duplicate_draft = Path(duplicate_base, "cases", "_drafts", "D-001_测试重复形状.md")
        run_cli(["hit", "D-001", "--note", "第二次命中", "--quiet"] + duplicate_common)
        competing = re.sub(r"(?m)^#\s+D-001\s+", "# C-001 ", read_text(duplicate_draft))
        competing = set_meta(competing, "状态", "正式")
        write_text(Path(duplicate_base, "cases", "C-001_测试重复形状.md"), competing)
        duplicate_before = snapshot_tree(duplicate_base)
        duplicate_output = run_cli(
            ["hit", "D-001", "--note", "第三次命中", "--quiet"] + duplicate_common,
            expected=1)
        check(snapshot_tree(duplicate_base) == duplicate_before and "同形状" in duplicate_output,
              "第三次命中出现重复形状时拒绝且不改盘")

        rollback_base = new_temp_casebook(temp)
        rollback_source = Path(temp, "rollback.md")
        rollback_source.write_text(source_text("测试回滚"), encoding="utf-8")
        rollback_common = ["--casebook", rollback_base]
        run_cli(["create", "--source", str(rollback_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + rollback_common)
        rollback_draft = Path(rollback_base, "cases", "_drafts", "D-001_测试回滚.md")
        run_cli(["hit", "D-001", "--note", "第二次命中", "--quiet"] + rollback_common)
        rollback_index = Path(rollback_base, "00_index.md")
        write_text(rollback_index, read_text(rollback_index).replace(
            "**对账行**", "[坏链](cases/missing.md)\n\n**对账行**", 1))
        rollback_before = snapshot_tree(rollback_base)
        rollback_output = run_cli(
            ["hit", "D-001", "--note", "第三次命中", "--quiet"] + rollback_common,
            expected=1)
        check(snapshot_tree(rollback_base) == rollback_before
              and "命中次数：2" in read_text(rollback_draft)
              and not Path(rollback_base, "cases", "C-001_测试回滚.md").exists()
              and "回滚" in rollback_output,
              "账目校验失败时第三次命中完整回滚")

        repeat_base = new_temp_casebook(temp)
        repeat_source = Path(temp, "repeat.md")
        repeat_source.write_text(source_text("测试重复说明"), encoding="utf-8")
        repeat_common = ["--casebook", repeat_base]
        run_cli(["create", "--source", str(repeat_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + repeat_common)
        run_cli(["hit", "D-001", "--note", "相同复发", "--quiet"] + repeat_common)
        repeat_before = snapshot_tree(repeat_base)
        run_cli(["hit", "D-001", "--note", "相同复发", "--quiet"] + repeat_common,
                expected=1)
        check(snapshot_tree(repeat_base) == repeat_before,
              "重复变体说明不增加次数")

        legacy_hit_base = new_temp_casebook(temp)
        legacy_hit = Path(legacy_hit_base, "cases", "_drafts", "D-001_旧草稿命中.md")
        write_text(legacy_hit, source_text("旧草稿自动命中"))
        legacy_hit_index = Path(legacy_hit_base, "00_index.md")
        write_text(legacy_hit_index, set_health(read_text(legacy_hit_index), 1, 1, 0))
        legacy_hit_readme = Path(legacy_hit_base, "cases", "_drafts", "README.md")
        write_text(legacy_hit_readme, re.sub(r"当前草稿数：\d+", "当前草稿数：1",
                                            read_text(legacy_hit_readme)))
        legacy_hit_before = snapshot_tree(legacy_hit_base)
        run_cli(["hit", "D-001", "--note", "不能猜次数", "--quiet",
                 "--casebook", legacy_hit_base], expected=1)
        check(snapshot_tree(legacy_hit_base) == legacy_hit_before,
              "旧草稿无计数不能自动命中")

        corrupt_base = new_temp_casebook(temp)
        corrupt_source = Path(temp, "corrupt.md")
        corrupt_source.write_text(source_text("测试坏计数"), encoding="utf-8")
        run_cli(["create", "--source", str(corrupt_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet", "--casebook", corrupt_base])
        corrupt_draft = Path(corrupt_base, "cases", "_drafts", "D-001_测试坏计数.md")
        write_text(corrupt_draft, re.sub(r"命中次数：1", "命中次数：3", read_text(corrupt_draft)))
        result = subprocess.run([sys.executable, CHECK_SCRIPT, "--casebook", corrupt_base],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", timeout=60)
        check(result.returncode == 1 and "命中次数" in result.stdout,
              "草稿达到三次未转正会被独立校验报红")

        mismatch_base = new_temp_casebook(temp)
        mismatch_source = Path(temp, "mismatch.md")
        mismatch_source.write_text(source_text("测试草稿数"), encoding="utf-8")
        run_cli(["create", "--source", str(mismatch_source), "--family", "§T 自测",
                 "--dedup-checked", "--quiet", "--casebook", mismatch_base])
        mismatch_readme = Path(mismatch_base, "cases", "_drafts", "README.md")
        write_text(mismatch_readme, re.sub(r"当前草稿数：1", "当前草稿数：9", read_text(mismatch_readme)))
        result = subprocess.run([sys.executable, CHECK_SCRIPT, "--casebook", mismatch_base],
                                stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                text=True, encoding="utf-8", errors="replace", timeout=60)
        check(result.returncode == 1 and "草稿数" in result.stdout,
              "草稿README数目不符会被独立校验报红")

        adjacent_base = new_temp_casebook(temp)
        adj_common = ["--casebook", adjacent_base]
        for shape in ("形状百", "形状千"):
            src = Path(temp, f"adj-{shape}.md")
            src.write_text(source_text(shape), encoding="utf-8")
            run_cli(["create", "--source", str(src), "--family", "§T 自测",
                     "--dedup-checked", "--quiet"] + adj_common)
        drafts = sorted(Path(adjacent_base, "cases", "_drafts").glob("D-*.md"))
        for draft, new_id in zip(drafts, ("D-100", "D-1000")):
            old_id = draft.name.split("_")[0]
            body = replace_id(read_text(draft), old_id, new_id)
            if new_id == "D-1000":
                body = body.replace("*变体*：无", "*变体*：\n- 关联 D-100 的实验记录")
            target = draft.with_name(draft.name.replace(old_id, new_id))
            draft.unlink()
            write_text(target, body)
        run_cli(["promote", "D-100", "--reason", "邻号共存自测", "--dedup-checked",
                 "--quiet"] + adj_common)
        thousand_text = read_text(Path(adjacent_base, "cases", "_drafts", "D-1000_形状千.md"))
        check(re.search(r"(?m)^#\s+D-1000\s", thousand_text) is not None,
              "邻号 D-1000 标题不被 D-100 转正改坏")
        check("关联 C-001 的实验记录" in thousand_text,
              "邻号共存时跨案例引用仍正确更新")

        substr_base = new_temp_casebook(temp)
        sub_common = ["--casebook", substr_base]
        src = Path(temp, "substr.md")
        src.write_text(source_text("子串判重"), encoding="utf-8")
        run_cli(["create", "--source", str(src), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + sub_common)
        run_cli(["hit", "D-001", "--note", "第一次复发", "--quiet"] + sub_common)
        run_cli(["hit", "D-001", "--note", "复发", "--quiet"] + sub_common)
        check(Path(substr_base, "cases", "C-001_子串判重.md").exists(),
              "子串 note 不再误拒（第三次命中自动转正）")
        dup_base = new_temp_casebook(temp)
        dup_common = ["--casebook", dup_base]
        src.write_text(source_text("精确判重"), encoding="utf-8")
        run_cli(["create", "--source", str(src), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + dup_common)
        run_cli(["hit", "D-001", "--note", "第一次复发", "--quiet"] + dup_common)
        run_cli(["hit", "D-001", "--note", "第一次复发", "--quiet"] + dup_common, expected=1)
        check(True, "完全相同 note 仍被精确去重拒绝")

        spin_base = new_temp_casebook(temp)
        spin_common = ["--casebook", spin_base]
        src.write_text(source_text("空转形状"), encoding="utf-8")
        run_cli(["create", "--source", str(src), "--family", "§T 自测",
                 "--dedup-checked", "--quiet"] + spin_common)
        spin_before = snapshot_tree(spin_base)
        run_cli(["discard", "D-001", "--reason", "空转测试", "--quiet"] + spin_common, expected=1)
        check(snapshot_tree(spin_base) == spin_before,
              "零沉淀丢弃被拒绝且整体回滚（X>0 而 Y=0）")
        keep_base = new_temp_casebook(temp)
        keep_common = ["--casebook", keep_base]
        for shape in ("保留形状", "丢弃形状"):
            src.write_text(source_text(shape), encoding="utf-8")
            run_cli(["create", "--source", str(src), "--family", "§T 自测",
                     "--dedup-checked", "--quiet"] + keep_common)
        run_cli(["discard", "D-001", "--reason", "重复形状", "--quiet"] + keep_common)
        check(read_health(read_text(Path(keep_base, "00_index.md"))) == (2, 1, 0),
              "正常丢弃 Y 回退 1")

        tx_a = Path(temp, "tx_a.md")
        tx_b = Path(temp, "tx_b.md")
        write_text(tx_a, "原始A")
        write_text(tx_b, "原始B")
        tx = Transaction()
        tx.set_text(str(tx_a), "新A")
        tx.set_text(str(tx_b), "新B")
        real_replace = os.replace
        replace_calls = {"n": 0}

        def flaky_replace(src, dst):
            replace_calls["n"] += 1
            if replace_calls["n"] == 2:
                raise OSError("模拟第二个文件替换失败")
            return real_replace(src, dst)

        os.replace = flaky_replace
        try:
            tx.commit()
            raise AssertionError("注入失败未触发")
        except OSError:
            pass
        finally:
            os.replace = real_replace
        check(read_text(tx_a) == "原始A" and read_text(tx_b) == "原始B"
              and not list(Path(temp).glob("*.tmp")),
              "事务回滚内容复原且不留 .tmp 残渣")

        sleeper = Path(temp, "sleeper.py")
        write_text(sleeper, "import time; time.sleep(30)\n")
        hang_base = new_temp_casebook(temp)
        saved_check, saved_timeout = CHECK_SCRIPT, CHECK_TIMEOUT
        globals()["CHECK_SCRIPT"] = str(sleeper)
        globals()["CHECK_TIMEOUT"] = 1
        readme = Path(hang_base, "cases", "_drafts", "README.md")
        original_readme = read_text(readme)
        tx = Transaction()
        tx.set_text(str(readme), "探针写入\n")
        try:
            commit_and_check(tx, hang_base, quiet=True)
            raise AssertionError("校验超时未触发")
        except CasebookError as error:
            check("超时" in str(error) and read_text(readme) == original_readme,
                  "账目校验超时回滚（子进程有 timeout）")
        finally:
            globals()["CHECK_SCRIPT"] = saved_check
            globals()["CHECK_TIMEOUT"] = saved_timeout
        saved_cloud, saved_btimeout = CLOUD_SCRIPT, BACKUP_TIMEOUT
        globals()["CLOUD_SCRIPT"] = str(sleeper)
        globals()["BACKUP_TIMEOUT"] = 1
        try:
            check(backup_after_write(hang_base, str(Path(temp, "no-cloud.json"))) == 2,
                  "云端备份超时返回待备份状态")
        finally:
            globals()["CLOUD_SCRIPT"] = saved_cloud
            globals()["BACKUP_TIMEOUT"] = saved_btimeout

    print(f"RESULT: {passed}/{total} PASS")
    return 0 if passed == total else 1


def build_parser():
    parser = argparse.ArgumentParser(description="ai-dev-gate 案例库草稿计数与自动转正")
    parser.add_argument("--selftest", action="store_true", help="运行临时案例库正反向自测")
    subparsers = parser.add_subparsers(dest="command")

    def add_base(subparser):
        subparser.add_argument("--casebook", default=DEFAULT_CASEBOOK)
        subparser.add_argument("--cloud-config", default=DEFAULT_CLOUD_CONFIG)
        subparser.add_argument("--no-cloud", action="store_true", help="仅写本地，不触发云端备份")
        subparser.add_argument("--quiet", action="store_true")

    create = subparsers.add_parser("create", help="新建草稿，命中次数从 1 开始")
    add_base(create)
    create.add_argument("--source", required=True)
    create.add_argument("--family", required=True)
    create.add_argument("--short-name")
    create.add_argument("--dedup-checked", action="store_true")

    hit = subparsers.add_parser("hit", help="记录一次同形状命中；第三次自动转正")
    add_base(hit)
    hit.add_argument("draft_id")
    hit.add_argument("--note", required=True)

    promote = subparsers.add_parser("promote", help="不足三次时人工转正")
    add_base(promote)
    promote.add_argument("draft_id")
    promote.add_argument("--reason", required=True)
    promote.add_argument("--family")
    promote.add_argument("--dedup-checked", action="store_true")

    discard = subparsers.add_parser("discard", help="人工丢弃草稿，Y 回退 1")
    add_base(discard)
    discard.add_argument("draft_id")
    discard.add_argument("--reason", required=True)

    status = subparsers.add_parser("status", help="列出草稿命中次数")
    add_base(status)
    return parser


def backup_after_write(base, cloud_config):
    try:
        result = subprocess.run(
            [sys.executable, CLOUD_SCRIPT, "backup", "--casebook", base, "--config", cloud_config],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            text=True, encoding="utf-8", errors="replace", timeout=BACKUP_TIMEOUT)
    except subprocess.TimeoutExpired:
        print(f"CLOUD BACKUP TIMEOUT（{BACKUP_TIMEOUT} 秒）")
        print("LOCAL WRITE PASS; CLOUD BACKUP PENDING")
        return 2
    if result.stdout:
        print(result.stdout, end="")
    if result.returncode != 0:
        print("LOCAL WRITE PASS; CLOUD BACKUP PENDING")
        return 2
    return 0


def main():
    args = build_parser().parse_args()
    if args.selftest:
        return selftest()
    if not args.command:
        build_parser().print_help()
        return 1
    base = os.path.abspath(os.path.expanduser(args.casebook))
    if not os.path.isdir(base):
        print(f"FAIL CASEBOOK 目录不存在：{base}")
        return 1
    try:
        if args.command == "create":
            create_case(base, args.source, args.family, args.dedup_checked,
                        args.short_name, args.quiet)
        elif args.command == "hit":
            hit_case(base, args.draft_id, args.note, args.quiet)
        elif args.command == "promote":
            promote_case(base, args.draft_id, args.reason, args.dedup_checked,
                         args.family, args.quiet)
        elif args.command == "discard":
            discard_case(base, args.draft_id, args.reason, args.quiet)
        elif args.command == "status":
            show_status(base)
        if args.command in ("create", "hit", "promote", "discard"):
            if args.no_cloud:
                print("CLOUD SKIPPED (--no-cloud)")
                return 0
            return backup_after_write(base, args.cloud_config)
        return 0
    except CasebookError as error:
        print("FAIL " + str(error))
        return 1
    except Exception as error:
        print(f"FAIL 未预期错误：{type(error).__name__}: {error}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
