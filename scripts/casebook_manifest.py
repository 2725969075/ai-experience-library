#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""casebook_manifest.py — deterministic casebook manifest (read-only).

Usage:
  python scripts/casebook_manifest.py --casebook <path> [--scope full|active|archive]
  python scripts/casebook_manifest.py --casebook <path> --output manifest.json
  python scripts/casebook_manifest.py --casebook <path> --compare baseline.json
"""
import argparse
import hashlib
import json
import os
import sys

if hasattr(sys.stdout, "reconfigure"):
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
if hasattr(sys.stderr, "reconfigure"):
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")

SCHEMA = "ai-experience-library-casebook-manifest-v1"
SCOPES = ("full", "active", "archive")


def file_sha256(path):
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for chunk in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def included(rel, scope):
    """Return whether a relative path belongs to a manifest scope."""
    if scope == "full":
        return True
    if scope == "archive":
        return rel.startswith("archive/")
    if scope == "active":
        if rel in ("00_index.md", "Rules_Structure.md"):
            return True
        if rel.startswith("cases/"):
            return not rel.startswith("cases/_drafts/")
        if rel.startswith("playbooks/"):
            return True
        return False
    raise ValueError("未知 manifest scope: {}".format(scope))


def build(root, scope="full"):
    if scope not in SCOPES:
        raise ValueError("未知 manifest scope: {}".format(scope))
    root = os.path.abspath(os.path.expanduser(root))
    entries = []
    total = 0
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames.sort()
        for name in sorted(filenames):
            path = os.path.join(dirpath, name)
            rel = os.path.relpath(path, root).replace(os.sep, "/")
            if not included(rel, scope):
                continue
            size = os.path.getsize(path)
            entries.append({"path": rel, "bytes": size, "sha256": file_sha256(path)})
            total += size
    digest = hashlib.sha256(
        "\n".join(item["path"] + " " + item["sha256"] for item in entries).encode("utf-8")
    ).hexdigest()
    return {
        "schema": SCHEMA,
        "scope": scope,
        "casebook": root,
        "files": len(entries),
        "bytes": total,
        "digest": digest,
        "entries": entries,
    }


def compare(manifest, baseline):
    diffs = []
    if baseline.get("scope") and manifest.get("scope") != baseline.get("scope"):
        diffs.append("scope {} != {}".format(manifest.get("scope"), baseline.get("scope")))
    for key in ("files", "bytes", "digest"):
        if manifest.get(key) != baseline.get(key):
            diffs.append("{} {} != {}".format(key, manifest.get(key), baseline.get(key)))
    current = {item["path"]: item for item in manifest.get("entries", [])}
    expected = {item["path"]: item for item in baseline.get("entries", [])}
    missing = sorted(set(expected) - set(current))
    extra = sorted(set(current) - set(expected))
    changed = sorted(path for path in set(current) & set(expected)
                     if current[path].get("sha256") != expected[path].get("sha256"))
    if missing:
        diffs.append("missing: " + ", ".join(missing[:10]))
    if extra:
        diffs.append("extra: " + ", ".join(extra[:10]))
    if changed:
        diffs.append("changed: " + ", ".join(changed[:10]))
    return diffs


def main():
    parser = argparse.ArgumentParser(description="casebook manifest (read-only)")
    parser.add_argument("--casebook", required=True)
    parser.add_argument("--scope", choices=SCOPES, default="full")
    parser.add_argument("--output")
    parser.add_argument("--compare")
    parser.add_argument("--summary", action="store_true")
    args = parser.parse_args()
    root = os.path.abspath(os.path.expanduser(args.casebook))
    if not os.path.isdir(root):
        print("FAIL 案例库目录不存在：" + root)
        return 2
    try:
        manifest = build(root, args.scope)
    except OSError as error:
        print("FAIL 读取失败：{}".format(error))
        return 1
    if args.compare:
        try:
            with open(args.compare, encoding="utf-8") as handle:
                baseline = json.load(handle)
        except (OSError, ValueError) as error:
            print("FAIL 基线不可读：{}".format(error))
            return 2
        diffs = compare(manifest, baseline)
        if diffs:
            print("DIFF " + "；".join(diffs))
            return 1
        print("MATCH scope={} files={} bytes={} digest={}".format(
            manifest["scope"], manifest["files"], manifest["bytes"], manifest["digest"]))
        return 0
    payload = json.dumps(manifest, ensure_ascii=False, indent=2) + "\n"
    if args.output:
        with open(args.output, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(payload)
        print("MANIFEST scope={} files={} bytes={} digest={} output={}".format(
            manifest["scope"], manifest["files"], manifest["bytes"],
            manifest["digest"], args.output))
    elif args.summary:
        print("MANIFEST scope={} files={} bytes={} digest={}".format(
            manifest["scope"], manifest["files"], manifest["bytes"],
            manifest["digest"]))
    else:
        sys.stdout.write(payload)
    return 0


if __name__ == "__main__":
    sys.exit(main())
