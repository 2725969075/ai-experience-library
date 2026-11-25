#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""privacy_filter.py — 写入前敏感信息过滤（Phase 2）.

BLOCK 命中时调用方必须拒绝写入；WARN 只提示，不改变写入结果。
只做确定性正则与编码复扫，不做语义改写，也不修改输入文本。
"""
import base64
import re
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

MAX_B64_CANDIDATES = 400
MAX_B64_TOKEN_CHARS = 65536
MAX_DECODED_CHARS = 4 * 1024 * 1024
MAX_DEPTH = 2

SECRET_RULES = [
    ("private-key-block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("aws-access-key", re.compile(r"\b(?:AKIA|ASIA)[0-9A-Z]{16}\b")),
    ("github-token", re.compile(r"(?i)gh[posur]_[A-Za-z0-9]{20,}")),
    ("github-pat", re.compile(r"(?i)github_pat_[A-Za-z0-9_]{20,}")),
    ("gitlab-token", re.compile(r"(?i)glpat-[A-Za-z0-9_-]{20,}")),
    ("openai-key", re.compile(r"(?i)\bsk-(?:ant-|proj-)?[A-Za-z0-9_-]{20,}\b")),
    ("google-api-key", re.compile(r"\bAIza[0-9A-Za-z_-]{35}\b")),
    ("slack-token", re.compile(r"\bxox[baprs]-[A-Za-z0-9-]{10,}\b")),
    ("jwt", re.compile(r"\beyJ[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\.[A-Za-z0-9_-]{8,}\b")),
    ("secret-assignment", re.compile(
        r"(?i)\b(api[_-]?key|access[_-]?key|secret[_-]?key|access[_-]?token|"
        r"auth[_-]?token|refresh[_-]?token|password|passwd|pwd)\s*[:=：]\s*"
        r"[\"']?[^\s\"']{12,}")),
    ("credential-url", re.compile(
        r"\b[a-zA-Z][a-zA-Z0-9+.-]{1,15}://[^/\s:@]{1,64}:[^/\s@]{1,64}@")),
    ("mobile-phone", re.compile(r"(?<!\d)(?:\+86[- ]?)?1[3-9]\d{9}(?!\d)")),
    ("id-card", re.compile(
        r"(?<!\d)\d{6}(?:19|20)\d{2}(?:0[1-9]|1[0-2])(?:0[1-9]|[12]\d|3[01])"
        r"\d{3}[\dXx](?!\d)")),
    ("email", re.compile(
        r"(?<![A-Za-z0-9._%+-])[A-Za-z0-9._%+-]{1,64}@"
        r"[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")),
]

HOME_RULES = [
    ("home-path", re.compile(r"(?i)\b[A-Za-z]:[\\/]Users[\\/][^\\/\s]+")),
    ("home-path", re.compile(r"/(?:home|Users)/[^/\s]+")),
]

WARN_RULES = [
    ("private-ip", re.compile(
        r"\b(?:10\.\d{1,3}\.\d{1,3}\.\d{1,3}|192\.168\.\d{1,3}\.\d{1,3}|"
        r"172\.(?:1[6-9]|2\d|3[01])\.\d{1,3}\.\d{1,3})\b")),
    ("other-abs-path", re.compile(r"(?<![A-Za-z0-9])[A-Za-z]:[\\/]")),
    ("other-abs-path", re.compile(r"\\\\[A-Za-z0-9_.-]+\\[^\\\s]+")),
]

URL_RE = re.compile(r"(?:https?|file|ssh|git)://\S+")
B64_CANDIDATE = re.compile(r"[A-Za-z0-9+/_-]{24,}={0,2}")
FULL_MASK_RULES = {"mobile-phone", "id-card", "email", "home-path",
                   "private-ip", "other-abs-path"}


def _line_of(text, index):
    return text.count("\n", 0, index) + 1


def _mask(rule, matched):
    if rule in FULL_MASK_RULES:
        return "***"
    return matched[:4] + "***"


def _finding(severity, rule, preview, line=None, field=None, encoded=None):
    return {"severity": severity, "rule": rule, "preview": preview,
            "line": line, "field": field, "encoded": encoded}


def _scan_plain(text, field=None, encoded=None):
    findings = []
    for rule, pattern in SECRET_RULES:
        for match in pattern.finditer(text):
            if rule == "email" and match.group(0).lower().startswith("git@"):
                continue
            findings.append(_finding(
                "BLOCK", rule, _mask(rule, match.group(0)),
                None if field else _line_of(text, match.start()),
                field, encoded))
    stripped = URL_RE.sub(lambda m: " " * len(m.group(0)), text)
    for rule, pattern in HOME_RULES:
        for match in pattern.finditer(stripped):
            findings.append(_finding(
                "BLOCK", rule, _mask(rule, match.group(0)),
                None if field else _line_of(text, match.start()),
                field, encoded))
    for rule, pattern in WARN_RULES:
        for match in pattern.finditer(stripped):
            findings.append(_finding(
                "WARN", rule, _mask(rule, match.group(0)),
                None if field else _line_of(text, match.start()),
                field, encoded))
    return findings


def _base64_payloads(text):
    budget_total = 0
    for index, match in enumerate(B64_CANDIDATE.finditer(text)):
        if index >= MAX_B64_CANDIDATES or budget_total >= MAX_DECODED_CHARS:
            return
        token = match.group(0)
        if len(token) > MAX_B64_TOKEN_CHARS:
            continue
        padded = token + "=" * (-len(token) % 4)
        try:
            payload = base64.b64decode(padded, altchars=b"-_", validate=False)
        except Exception:
            continue
        if not payload:
            continue
        try:
            decoded = payload.decode("utf-8")
        except UnicodeDecodeError:
            continue
        if not decoded.strip():
            continue
        budget_total += len(decoded)
        yield decoded


def _scan_view(text, field=None, encoded=None):
    findings = _scan_plain(text, field=field, encoded=encoded)
    seen = {text}
    queue = [(text, 0)]
    while queue:
        current, depth = queue.pop(0)
        if depth >= MAX_DEPTH:
            continue
        for decoded in _base64_payloads(current):
            if decoded in seen:
                continue
            seen.add(decoded)
            label = "base64" if encoded is None else encoded + "/base64"
            findings.extend(_scan_plain(decoded, field=field, encoded=label))
            queue.append((decoded, depth + 1))
    return findings


def _dedupe(findings):
    result = []
    seen = set()
    for item in findings:
        key = (item["severity"], item["rule"], item["line"], item["field"],
               item["encoded"], item["preview"])
        if key in seen:
            continue
        seen.add(key)
        result.append(item)
    result.sort(key=lambda f: (f["encoded"] or "", f["line"] or 0, f["rule"]))
    return result


def scan_text(text):
    """扫描单段文本；返回 findings（可能为空）。"""
    return _dedupe(_scan_view(text or ""))


def scan_field(text, field):
    """扫描命令行参数字段；行号不适用，用 field 标记。"""
    return _dedupe(_scan_view(text or "", field=field))


def _text_views(raw):
    views = [("utf-8", raw.decode("utf-8", errors="replace"))]
    if raw.startswith(b"\xef\xbb\xbf"):
        views.append(("utf-8-sig", raw.decode("utf-8-sig", errors="replace")))
    if raw.startswith((b"\xff\xfe", b"\xfe\xff")) or b"\x00" in raw[:4096]:
        for encoding in ("utf-16", "utf-16-le", "utf-16-be"):
            try:
                decoded = raw.decode(encoding)
            except UnicodeDecodeError:
                continue
            if all(decoded != text for _, text in views):
                views.append((encoding, decoded))
    return views


def scan_bytes(raw):
    """扫描原始字节；显式检查 UTF-8 与 UTF-16 视图。"""
    findings = []
    for encoding, text in _text_views(raw):
        label = None if encoding == "utf-8" else encoding
        findings.extend(_scan_view(text, encoded=label))
    return _dedupe(findings)


def scan_file(path):
    with open(path, "rb") as handle:
        return scan_bytes(handle.read())


def split_findings(findings):
    blocked = [item for item in findings if item["severity"] == "BLOCK"]
    warned = [item for item in findings if item["severity"] == "WARN"]
    return blocked, warned


def format_finding(item):
    prefix = "BLOCKED" if item["severity"] == "BLOCK" else "WARN privacy:"
    if item.get("field"):
        location = "field={}".format(item["field"])
    else:
        location = "line={}".format(item.get("line") or 1)
    encoded = " encoded={}".format(item["encoded"]) if item.get("encoded") else ""
    return "{} {} {}{} preview={}".format(
        prefix, item["rule"], location, encoded, item["preview"])


def selftest():
    passed = 0

    def check(condition, label):
        nonlocal passed
        if not condition:
            raise AssertionError(label)
        passed += 1
        print("PASS " + label)

    def assert_block(sample, rule):
        findings = scan_text(sample)
        blocked, _ = split_findings(findings)
        joined = "\n".join(format_finding(item) for item in blocked)
        check(any(item["rule"] == rule for item in blocked),
              "命中 {}".format(rule))
        check(sample not in joined, "{} 掩码不回显完整值".format(rule))

    secret_value = "K" * 16
    secret_line = "password" + "=" + secret_value
    assert_block("-----BEGIN " + "RSA PRIVATE KEY-----", "private-key-block")
    assert_block("AKIA" + "A" * 16, "aws-access-key")
    assert_block("ghp_" + "B" * 30, "github-token")
    assert_block("github_pat_" + "C" * 30, "github-pat")
    assert_block("glpat-" + "D" * 25, "gitlab-token")
    assert_block("sk-proj-" + "E" * 24, "openai-key")
    assert_block("AIza" + "F" * 35, "google-api-key")
    assert_block("xoxb-" + "G" * 20, "slack-token")
    assert_block("eyJ" + "H" * 10 + "." + "I" * 10 + "." + "J" * 10, "jwt")
    assert_block(secret_line, "secret-assignment")
    assert_block("https://" + "user" + ":" + "L" * 12 + "@example.com",
                 "credential-url")
    assert_block("1" + "38" + "00138000", "mobile-phone")
    assert_block("110101" + "1990" + "01" + "01" + "123" + "4", "id-card")
    assert_block("alice" + "@example.com", "email")
    assert_block("C" + ":" + chr(92) + "Users" + chr(92) + "alice", "home-path")
    assert_block("/" + "home" + "/" + "alice", "home-path")

    clean = [
        "订单号 123456789012345678",
        "sk-short 只是说明文字",
        "token 是访问凭证，不是值",
        "https://example.com/docs",
        "git@github.com:org/repo.git",
        "正常中文描述，没有任何敏感内容。",
    ]
    for sample in clean:
        findings = scan_text(sample)
        blocked, _ = split_findings(findings)
        check(not blocked, "负例不误报：{}".format(sample[:12]))

    url_home = "https://example.com" + "/" + "home" + "/" + "alice/page"
    findings = scan_text(url_home)
    check(not any(item["rule"] == "home-path" for item in findings),
          "URL 内的家目录同形路径不误报")

    blocked, warned = split_findings(scan_text("192.168.1.10"))
    check(not blocked and any(item["rule"] == "private-ip" for item in warned),
          "私网地址只 WARN")

    blocked, warned = split_findings(
        scan_text("D" + ":" + chr(92) + "tools" + chr(92) + "x"))
    check(not blocked and any(item["rule"] == "other-abs-path" for item in warned),
          "其他绝对路径只 WARN")

    encoded = base64.b64encode(secret_line.encode("utf-8")).decode("ascii")
    blocked, _ = split_findings(scan_text(encoded))
    check(any(item["rule"] == "secret-assignment" and item["encoded"] == "base64"
              for item in blocked), "Base64 内容解码复扫命中")
    joined = "\n".join(format_finding(item) for item in blocked)
    check(encoded not in joined, "Base64 命中不回显完整编码串")

    utf16 = secret_line.encode("utf-16")
    blocked, _ = split_findings(scan_bytes(utf16))
    check(any(item["rule"] == "secret-assignment" and item["encoded"] is not None
              for item in blocked), "UTF-16 内容复扫命中")
    joined = "\n".join(format_finding(item) for item in blocked)
    check(secret_line not in joined, "UTF-16 命中不回显完整值")

    field_value = "ghp_" + "M" * 30
    field_findings = scan_field(field_value, "--tags")
    field_blocked, _ = split_findings(field_findings)
    check(field_blocked and field_blocked[0]["field"] == "--tags",
          "参数字段命中带 field 标记")
    check(field_value not in "\n".join(
        format_finding(item) for item in field_blocked),
        "参数字段掩码不回显完整值")

    print("RESULT: {} PASS".format(passed))
    return 0


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    if "--selftest" in argv:
        return selftest()
    print("usage: python scripts/privacy_filter.py --selftest")
    return 2


if __name__ == "__main__":
    sys.exit(main())
