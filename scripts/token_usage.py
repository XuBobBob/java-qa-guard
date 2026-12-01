#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""java-qa-guard 收尾 token 统计（纯标准库，只读、不阻断）。

由 hooks/hooks.json 的 Stop 事件调用，stdin 为 Claude Code 的 hook JSON：
  {"session_id": "...", "transcript_path": "...", "hook_event_name": "Stop", ...}

数据源：会话 jsonl 里最后一条 {"type": "cost-state", "modelUsage": {...}}。
口径：会话累计值（含缓存读），**不是本次任务的精确增量**，输出里会如实注明。

也可手动运行：python token_usage.py <transcript_path 或 session_id>
脚本永远 exit 0，读不到数据时输出提示而不是报错中断。
"""
import json
import os
import sys

FIELDS = (
    ("inputTokens", "输入"),
    ("outputTokens", "输出"),
    ("cacheReadInputTokens", "缓存读"),
    ("cacheCreationInputTokens", "缓存写"),
    ("thinkingTokens", "思考"),
)


def find_transcript(argv, hook):
    if len(argv) > 1 and argv[1]:
        return argv[1]
    path = hook.get("transcript_path") or ""
    if path:
        return path
    sid = hook.get("session_id") or ""
    if not sid:
        return ""
    # 兜底：在 ~/.claude/projects 下找 <session_id>.jsonl
    base = os.path.join(os.path.expanduser("~"), ".claude", "projects")
    for root, _dirs, files in os.walk(base):
        candidate = os.path.join(root, sid + ".jsonl")
        if os.path.isfile(candidate):
            return candidate
    return ""


def scan_started(path):
    """hook 调用时（无命令行参数）只在会话里出现过 /qa-scan 才打印，避免每次对话都输出噪音。"""
    if not path or not os.path.isfile(path):
        return False
    try:
        with open(path, "r", encoding="utf-8", errors="replace") as fh:
            for line in fh:
                if "qa-scan" in line or "java-qa-guard" in line:
                    return True
    except OSError:
        return False
    return False


def read_last_cost_state(path):
    if not path or not os.path.isfile(path):
        return None
    # cost-state 可能在文件中任意位置，取最后一条
    found = None
    with open(path, "r", encoding="utf-8", errors="replace") as fh:
        for line in fh:
            line = line.strip()
            if not line or '"cost-state"' not in line:
                continue
            try:
                data = json.loads(line)
            except ValueError:
                continue
            if data.get("type") == "cost-state":
                found = data
    return found


def main():
    raw = ""
    try:
        raw = sys.stdin.read()
    except Exception:
        pass
    try:
        hook = json.loads(raw) if raw.strip() else {}
    except ValueError:
        hook = {}

    path = find_transcript(sys.argv, hook)
    # 手动运行（带参数）总是打印；hook 调用只在本次会话确实跑过 /qa-scan 时打印
    manual = len(sys.argv) > 1 and bool(sys.argv[1])
    if not manual and not scan_started(path):
        return
    state = read_last_cost_state(path)
    if not state:
        print("java-qa-guard：无法读取 token 统计（未找到会话 cost-state；transcript=%s）"
              % (path or "未提供"))
        return

    usage = state.get("modelUsage") or {}
    totals = {key: 0 for key, _ in FIELDS}
    per_model = []
    for model, item in usage.items():
        if not isinstance(item, dict):
            continue
        for key, _ in FIELDS:
            value = item.get(key, 0)
            if isinstance(value, (int, float)):
                totals[key] += int(value)
        per_model.append("%s 输入=%s/输出=%s" % (
            model, item.get("inputTokens", 0), item.get("outputTokens", 0)))

    # 合计 = 输入 + 输出（缓存读写已包含在 inputTokens 口径里，不重复累加）
    total = totals["inputTokens"] + totals["outputTokens"]
    parts = " / ".join("%s %s" % (label, totals[key]) for key, label in FIELDS
                       if totals[key])
    print("java-qa-guard 本次会话累计 Token：%s ｜ 合计(输入+输出) %s" % (parts, total))
    if per_model:
        print("  按模型：%s" % "；".join(per_model))
    print("  口径：会话累计值，含缓存读，不是本次任务的精确增量；数据源 cost-state.modelUsage。")


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:  # 统计失败绝不阻断 Stop
        print("java-qa-guard：token 统计失败（%s: %s），不影响任务结束"
              % (type(exc).__name__, exc))
    sys.exit(0)
