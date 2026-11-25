#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""check_casebook.py — CASEBOOK 账目机器校验（S 层闸门）

用法：python scripts/check_casebook.py [--casebook <path>] [--protocol 协议文件 ...]
      python scripts/check_casebook.py --selftest（临时账本自测，不依赖真实案例库）
      缺省账本：~/.ai-casebook
      缺省协议：references/protocol-v3.4.md、SKILL.md

校验项（对应《Rules_Structure.md》）：
  1. 对账行：索引条目数 = C-*.md 文件数（不含 _drafts/）
  1b. 编号唯一性：正式 C- 文件名之间、索引登记行之间都不得重复
  2. 健康行：存在、格式合法、满足 X ≥ Y ≥ Z ≥ 0
  2b. 转正链：Z>0 时必须存在 D-→C- 链，且链内 C- 条数 = Z
  3. 断链：索引里每个详情链接指向真实存在的文件
  4. 孤儿文件：cases/ 下存在但索引未登记的 C- 文件
  4b. 变体小节：每个 C- 文件必须有 *变体* 小节头（空占位也算合规），
      否则「归入 C-xxx 变体」会指向不存在的落点
  4c. 正文编号：C-/D- 文件一级标题里的编号必须与文件名一致；
      只看文件名和索引登记会放过正文篡改（裸替换编号损坏的根因）
  5. 编号冲突：_drafts/ 的 D- 编号之间不重复
  5b. 草稿计数：受管草稿次数从 1 起且未到 3；到 3 必须已转正
  5c. 草稿数：_drafts/README.md 的当前草稿数必须等于实际 D- 文件数
  6. 协议引用完整性：协议文件里 [案 C-xxx] 引用的编号必须真实存在；
     例外：assets/external_case_ids.txt 登记的作者库编号允许本地缺失（包内不携带案例数据）
  7. D- 引用扫描：协议里不得出现引用形态的未转正草稿编号
  8. 操作知识层：playbooks/ 存在时，手册索引↔手册文件断链/孤儿目录、
     案例/草稿里 playbooks/ 指针的存在性（缺省 playbooks/ 时跳过，向后兼容）

计数口径（写死，勿凭记忆）：勘误行（形状名列含「已并入」）计入索引提及、
不计入有效条目；存档文件必须放 cases/ 子目录——本脚本只数 cases/ 根目录
的 C-*.md，平铺回根目录会破坏对账。草稿区 _drafts/ 完全不参与对账
（对账行「不含 _drafts/」即此意）。

退出码：0 = 全绿；1 = 存在失败项（失败清单见 stdout）。
—— 退出码本身是被验对象：先 echo $? == 0 见它绿，再信它的绿（C-008）。
"""
import os, re, sys, glob
from pathlib import Path

# Windows 控制台/管道默认 GBK 时，末行「✓」会抛 UnicodeEncodeError 使全绿变退出码 1
if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
REPO_ROOT = os.path.dirname(SCRIPT_DIR)
DEFAULT_CASEBOOK = str(Path.home() / ".ai-casebook")
EXTERNAL_IDS_FILE = os.path.join(REPO_ROOT, "assets", "external_case_ids.txt")

external_ids = set()
if os.path.exists(EXTERNAL_IDS_FILE):
    for _line in open(EXTERNAL_IDS_FILE, encoding="utf-8"):
        _m = re.match(r"\s*(C-\d+)\b", _line)
        if _m:
            external_ids.add(_m.group(1))

# 参数：--casebook 覆盖账本；--protocol 可重复
def selftest():
    import shutil
    import subprocess
    import tempfile
    passed = 0
    total = 9

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print(f"PASS {label}")

    def run(args):
        r = subprocess.run([sys.executable] + args, capture_output=True,
                           text=True, encoding="utf-8", errors="replace")
        return r.returncode, (r.stdout or "")

    sys.path.insert(0, SCRIPT_DIR)
    import manage_casebook as mc
    manage = os.path.join(SCRIPT_DIR, "manage_casebook.py")
    init = os.path.join(SCRIPT_DIR, "init_casebook.py")
    with tempfile.TemporaryDirectory(prefix="check-casebook-selftest-") as temp:
        base = os.path.join(temp, "book")
        code, _ = run([init, "--target", base])
        check(code == 0, "种子账本初始化")
        src = os.path.join(temp, "s.md")
        with open(src, "w", encoding="utf-8") as h:
            h.write(mc.source_text("自测形状"))
        code, out = run([manage, "create", "--casebook", base, "--source", src,
                         "--family", "自测族", "--dedup-checked", "--no-cloud"])
        check(code == 0, "建草稿")
        code, out = run([os.path.abspath(__file__), "--casebook", base])
        check(code == 0, "草稿账本全绿")
        code, out = run([manage, "promote", "D-001", "--casebook", base,
                         "--reason", "自测转正", "--dedup-checked", "--no-cloud"])
        check(code == 0, "转正")
        code, out = run([os.path.abspath(__file__), "--casebook", base])
        check(code == 0, "转正后账本全绿")
        cfile = sorted(glob.glob(os.path.join(base, "cases", "C-*.md")))[0]
        duplicate = cfile[:-3] + "_重复副本.md"
        shutil.copy2(cfile, duplicate)
        code, out = run([os.path.abspath(__file__), "--casebook", base])
        check(code == 1 and "正式案例编号重复" in out, "同号正式案例被独立校验报红")
        os.unlink(duplicate)
        text = open(cfile, encoding="utf-8").read()
        with open(cfile, "w", encoding="utf-8") as h:
            h.write(re.sub(r"(?m)^# C-\d+", "# C-999", text, count=1))
        code, out = run([os.path.abspath(__file__), "--casebook", base])
        check(code == 1 and "正文编号与文件名不一致" in out,
              "篡改正式案例正文编号被独立校验报红")
        with open(cfile, "w", encoding="utf-8") as h:
            h.write(text)
        src2 = os.path.join(temp, "s2.md")
        with open(src2, "w", encoding="utf-8") as h:
            h.write(mc.source_text("自测形状二"))
        code, out = run([manage, "create", "--casebook", base, "--source", src2,
                         "--family", "自测族", "--dedup-checked", "--no-cloud"])
        check(code == 0, "再建草稿")
        dfile = sorted(glob.glob(os.path.join(base, "cases", "_drafts", "D-*.md")))[0]
        dtext = open(dfile, encoding="utf-8").read()
        with open(dfile, "w", encoding="utf-8") as h:
            h.write(re.sub(r"(?m)^# D-\d+", "# D-999", dtext, count=1))
        code, out = run([os.path.abspath(__file__), "--casebook", base])
        check(code == 1 and "正文编号与文件名不一致" in out,
              "篡改草稿正文编号被独立校验报红")
    print(f"RESULT: {passed}/{total} PASS")
    return 0


casebook_arg = None
protocol_args = []
_args = sys.argv[1:]
_i = 0
while _i < len(_args):
    if _args[_i] == "--casebook" and _i + 1 < len(_args):
        _i += 1
        casebook_arg = _args[_i]
    elif _args[_i] == "--protocol" and _i + 1 < len(_args):
        _i += 1
        protocol_args.append(_args[_i])
    elif _args[_i] == "--selftest":
        sys.exit(selftest())
    elif _args[_i] in ("-h", "--help"):
        print(__doc__)
        sys.exit(0)
    elif not _args[_i].startswith("-"):
        casebook_arg = _args[_i]
    _i += 1

BASE = os.path.normpath(casebook_arg) if casebook_arg else DEFAULT_CASEBOOK
if not os.path.isdir(BASE):
    init_path = os.path.join(SCRIPT_DIR, "init_casebook.py")
    print(f'CASEBOOK 目录不存在: {BASE}；先运行 python "{init_path}" 初始化。')
    sys.exit(1)

INDEX = os.path.join(BASE, "00_index.md")
CASES = os.path.join(BASE, "cases")
DRAFTS = os.path.join(CASES, "_drafts")

fails = []
def fail(msg):
    fails.append(msg)

index_text = open(INDEX, encoding="utf-8").read() if os.path.exists(INDEX) else ""
if not index_text:
    fail(f"索引文件不存在或为空: {INDEX}")

# ---- 1. 对账行 ----
c_files = sorted(glob.glob(os.path.join(CASES, "C-*.md")))
c_id_list = [os.path.basename(f).split("_")[0] for f in c_files]
c_ids = set(c_id_list)
dup_c = sorted({cid for cid in c_id_list if c_id_list.count(cid) > 1})
if dup_c:
    fail(f"正式案例编号重复: {dup_c}（编号一次性分配，永不复用）")
idx_ids = set()
idx_rows = []
for _line in index_text.splitlines():
    _m = re.match(r"\| (C-\d+) \| ([^|]+) \|", _line)
    if _m and "已并入" not in _m.group(2):   # 勘误行不计入有效条目（计数口径见 docstring）
        idx_ids.add(_m.group(1))
        idx_rows.append(_m.group(1))
dup_idx = sorted({cid for cid in idx_rows if idx_rows.count(cid) > 1})
if dup_idx:
    fail(f"索引登记了重复编号: {dup_idx}")
ledger = re.search(r"\*\*对账行\*\*[：:].*?=\s*(\d+)\s*=\s*详情文件数(?:（不含 _drafts/）)?\s*=\s*(\d+)", index_text)
if not ledger:
    fail("对账行缺失或格式不合法")
elif int(ledger.group(1)) != len(c_ids) or int(ledger.group(2)) != len(c_ids):
    fail(f"对账行数字与实际不符: 行内 {ledger.group(1)}/{ledger.group(2)} vs 实际 {len(c_ids)}")
if idx_ids != c_ids:
    only_idx = sorted(idx_ids - c_ids)
    only_fs = sorted(c_ids - idx_ids)
    if only_idx:
        fail(f"索引登记但文件缺失: {only_idx}")
    if only_fs:
        fail(f"文件存在但索引未登记: {only_fs}")

# ---- 2. 健康行 ----
# 格式：**健康行**：...定义...；当前：X=0 / Y=0 / Z=0（...）
# 数值在"当前：X=n / Y=n / Z=n"段；定义句里的 X/Y/Z 是字面字母，不抓。
if "健康行" not in index_text:
    fail("健康行缺失（索引尾部必须有健康行）")
health = re.search(r"当前[：:]\s*X\s*=\s*(\d+)\s*/\s*Y\s*=\s*(\d+)\s*/\s*Z\s*=\s*(\d+)", index_text)
if not health:
    fail("健康行数值缺失或格式不合法（应为「当前：X=n / Y=n / Z=n」）")
else:
    x, y, z = map(int, health.groups())
    if not (x >= y >= z >= 0):
        fail(f"健康行单调性违反: X={x} Y={y} Z={z} 要求 X≥Y≥Z≥0")
    if x > 0 and y == 0:
        fail(f"健康行沉淀失败状态: X={x}>0 而 Y=0 —— 必须在交付报告上报原因")

# ---- 2b. 转正链（Z>0 时必须能追到 D-→C- 路径）----
if health:
    z = int(health.group(3))
    chain = re.search(r"\*\*转正链\*\*[：:]([^\n]+)", index_text)
    if z > 0 and not chain:
        fail("健康行 Z>0 但缺少**转正链**行：账目数字无法追溯到 D-→C- 路径")
    elif chain:
        pairs = re.findall(r"(D-\d+)\s*(?:→|->)\s*(C-\d+)", chain.group(1))
        chain_cids = {c for _, c in pairs}
        if len(chain_cids) != z:
            fail(f"转正链条数与 Z 不符: 链内 {len(chain_cids)} 条 vs Z={z}")
        unknown = sorted(chain_cids - c_ids)
        if unknown:
            fail(f"转正链引用了不存在的正式案例: {unknown}")

# ---- 3. 断链 ----
for link in re.findall(r"\]\((cases/[^)]+)\)", index_text):
    if not os.path.exists(os.path.join(BASE, link)):
        fail(f"索引断链: {link}")

# ---- 4. 孤儿文件 ----
for f in c_files:
    cid = os.path.basename(f).split("_")[0]
    if cid not in idx_ids:
        fail(f"孤儿文件（索引未登记）: {cid}")

# ---- 4b. 变体小节与受管正式案例元数据 ----
for f in c_files:
    text = open(f, encoding="utf-8").read()
    cid = os.path.basename(f).split("_")[0]
    title = re.search(r"(?m)^#\s+([CD]-\d+)\b", text)
    if not title:
        fail(f"案例标题缺少编号（正文无法对账）: {os.path.basename(f)}")
    elif title.group(1) != cid:
        fail(f"正文编号与文件名不一致: {os.path.basename(f)} 标题={title.group(1)}")
    if not re.search(r"(?m)^\*变体\*", text):
        fail(f"案例缺少 *变体* 小节头（变体落点会悬空）: {os.path.basename(f)}")
    hits_match = re.search(r"(?m)^> 命中次数：(\d+)\s*$", text)
    if hits_match:
        hits = int(hits_match.group(1))
        if not re.search(r"(?m)^> 家族：.+$", text) or not re.search(r"(?m)^> 状态：正式\s*$", text):
            fail(f"受管正式案例缺少家族或正式状态: {os.path.basename(f)}")
        if hits < 1:
            fail(f"正式案例命中次数非法: {os.path.basename(f)}")
        records = sorted(set(int(n) for n in re.findall(r"（命中 (\d+)/3）", text)))
        expected = list(range(2, hits + 1))
        if records != expected:
            fail(f"正式案例命中记录与次数不符: {os.path.basename(f)} 次数={hits} 记录={records}")

# ---- 5. 草稿编号、计数与草稿数 ----
d_paths = sorted(glob.glob(os.path.join(DRAFTS, "D-*.md")))
if os.path.isdir(DRAFTS):
    d_ids = [re.match(r"(D-\d+)", os.path.basename(f)).group(1)
             for f in d_paths
             if re.match(r"(D-\d+)", os.path.basename(f))]
    dups = {d for d in d_ids if d_ids.count(d) > 1}
    if dups:
        fail(f"草稿编号重复: {sorted(dups)}")
    for f in d_paths:
        text = open(f, encoding="utf-8").read()
        did = re.match(r"(D-\d+)", os.path.basename(f)).group(1)
        title = re.search(r"(?m)^#\s+([CD]-\d+)\b", text)
        if not title:
            fail(f"草稿标题缺少编号（正文无法对账）: {os.path.basename(f)}")
        elif title.group(1) != did:
            fail(f"正文编号与文件名不一致: {os.path.basename(f)} 标题={title.group(1)}")
        hits_match = re.search(r"(?m)^> 命中次数：(\d+)\s*$", text)
        if hits_match:
            hits = int(hits_match.group(1))
            if not re.search(r"(?m)^> 家族：.+$", text) or not re.search(r"(?m)^> 状态：草稿\s*$", text):
                fail(f"受管草稿缺少家族或草稿状态: {os.path.basename(f)}")
            if hits < 1:
                fail(f"草稿命中次数非法: {os.path.basename(f)}")
            if hits >= 3:
                fail(f"草稿命中次数已达到 3 但尚未转正: {os.path.basename(f)}")
            records = sorted(set(int(n) for n in re.findall(r"（命中 (\d+)/3）", text)))
            expected = list(range(2, hits + 1))
            if records != expected:
                fail(f"草稿命中记录与次数不符: {os.path.basename(f)} 次数={hits} 记录={records}")
    draft_readme = os.path.join(DRAFTS, "README.md")
    draft_text = open(draft_readme, encoding="utf-8").read() if os.path.exists(draft_readme) else ""
    count_match = re.search(r"当前草稿数[：:]\s*(\d+)", draft_text)
    if not count_match:
        fail("草稿区 README 缺少当前草稿数")
    elif int(count_match.group(1)) != len(d_paths):
        fail(f"草稿数不符: README={count_match.group(1)} 实际={len(d_paths)}")

# ---- 6+7. 协议引用完整性 + D- 引用扫描 ----
proto_candidates = protocol_args or [
    os.path.join(REPO_ROOT, "references", "protocol-v3.4.md"),
    os.path.join(REPO_ROOT, "SKILL.md"),
]
proto_candidates = [p for p in proto_candidates if os.path.exists(p)]
if proto_candidates:
    proto = "\n".join(open(p, encoding="utf-8").read() for p in proto_candidates)
    refs = set(re.findall(r"\[案 (C-\d+)\]", proto))
    missing = refs - c_ids - external_ids
    if missing:
        fail(f"协议引用了不存在的案例（引用≠存在）: {sorted(missing)}")
    allowed_missing = sorted((refs - c_ids) & external_ids)
    if allowed_missing:
        print(f"协议引用: {len(allowed_missing)} 个内置编号本地不存在"
              f"（已按 assets/external_case_ids.txt 放行）")
    # 第 7 项：D- 草稿引用扫描（未转正不可引用；只匹配引用形态，
    # 「已起草 D-001」属提及形态，天然不匹配以下模式）
    d_tups = re.findall(r"\[案 (D-\d+)\]|依据 (D-\d+)|按 (D-\d+)\b|参照 (D-\d+)", proto)
    d_hit = sorted({g for tup in d_tups for g in tup if g})
    if d_hit:
        fail(f"协议引用了未转正草稿（D- 未转正 = 未验收）: {d_hit}")
    print("协议: " + ", ".join(os.path.relpath(p, REPO_ROOT) for p in proto_candidates))
else:
    fail("未找到协议文件（references/protocol-v3.4.md 或 SKILL.md），第 6/7 项引用检查无法执行"
         "——静默跳过=S1 铁律禁止的形状；缺协议必须退出非 0，不能当作通过")

# ---- 8. 操作知识层（playbooks）对账：索引↔手册文件↔案例指针 ----
# playbooks/ 缺省时跳过（向后兼容）；存在则手册索引必须在、链接不悬空、无孤儿目录。
PLAYBOOKS = os.path.join(BASE, "playbooks")
PB_INDEX = os.path.join(PLAYBOOKS, "00_playbooks_index.md")
if os.path.isdir(PLAYBOOKS):
    pb_text = open(PB_INDEX, encoding="utf-8").read() if os.path.exists(PB_INDEX) else ""
    if not pb_text:
        fail(f"playbooks/ 存在但手册索引缺失或为空: {PB_INDEX}")
    pb_links = set()
    for link in re.findall(r"\]\(([^)]+)\)", pb_text):
        if link.startswith(("http://", "https://", "#")):
            continue
        pb_links.add(link.replace("\\", "/"))
        if not os.path.exists(os.path.join(PLAYBOOKS, link)):
            fail(f"手册索引断链: {link}")
    for d in sorted(os.listdir(PLAYBOOKS)):
        dp = os.path.join(PLAYBOOKS, d)
        if not os.path.isdir(dp):
            continue
        manual = os.path.join(d, "manual.md").replace("\\", "/")
        if not os.path.exists(os.path.join(dp, "manual.md")):
            fail(f"手册目录缺 manual.md: {d}/")
        elif manual not in pb_links:
            fail(f"孤儿手册（手册索引未登记）: {d}/")
    # 案例/草稿里的 playbooks/ 指针必须指向真实文件（「操作知识」指针行不悬空）
    for f in c_files + glob.glob(os.path.join(DRAFTS, "D-*.md")):
        text = open(f, encoding="utf-8").read()
        for ptr in re.findall(r"playbooks/[^\s)）」，。；、`（(]+", text):
            ptr = ptr.rstrip("/")
            if not os.path.exists(os.path.join(BASE, ptr)):
                fail(f"案例操作知识指针断链: {os.path.basename(f)} -> {ptr}")
    print(f"操作手册: {len(pb_links)} 本登记 / "
          f"{sum(1 for d in os.listdir(PLAYBOOKS) if os.path.isdir(os.path.join(PLAYBOOKS, d)))} 个目录")
else:
    print("操作手册: playbooks/ 不存在，跳过（向后兼容）")

# ---- 结果 ----
print(f"对账: 索引 {len(idx_ids)} 条有效 / 实际文件 {len(c_ids)} 个")
if health:
    print(f"健康行: X={health.group(1)} Y={health.group(2)} Z={health.group(3)}")
print(f"断链/孤儿/草稿冲突/引用: 共 {len(fails)} 项失败" if fails else "断链/孤儿/草稿冲突/引用: 全部通过")

if fails:
    print("\n失败清单:")
    for f in fails:
        print(f"  ✗ {f}")
    sys.exit(1)
print("\n✓ CASEBOOK 账目全绿")
sys.exit(0)
