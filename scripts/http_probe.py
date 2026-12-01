#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""java-qa-guard 动态用例执行器（纯标准库，无第三方依赖）。

安全约束见 references/env-guardrails.md：
  - 目标地址必须命中用户显式提供的白名单，且拒绝生产语义特征与云元数据地址
  - 默认只发只读请求；写操作必须同时满足 QA_ALLOW_MUTATING=true 且用例 confirmed=true
  - token 是本次唯一放宽项：允许出现在单次 Bash 调用参数中（QA_TOKEN 原文 + 用户随 token
    一并提供、原样使用的 QA_AUTH_HEADER），必须原样注入鉴权头，不加前缀、不掩码、不改 key；
    不得出现在用例 JSON、文件、报告、stdout 或最终回显中（输出里一律掩码）
  - 密码、账号 ID、AK/SK 等其它高危凭据保持现状：全程掩码，不得进 Bash 调用参数/文件/输出
  - 单请求超时、并发上限、总时长上限、连续 5xx 熔断、响应体截断与脱敏
  - 版本号不硬编码：运行时从 ../.claude-plugin/plugin.json 的 version 读取

用法：用例 JSON 从 stdin 传入，结果 JSON 逐行写到 stdout。
退出码：0 正常 / 2 配置或白名单拒绝 / 3 熔断或总时长超限。
"""
import ipaddress
import json
import os
import re
import socket
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor, as_completed

# ---------------------------------------------------------------- 配置读取

def env_int(name, default, minimum, maximum):
    try:
        value = int(os.environ.get(name, str(default)))
    except ValueError:
        value = default
    return max(minimum, min(maximum, value))


def plugin_version():
    """版本号唯一来源是 .claude-plugin/plugin.json，运行时相对本脚本读取。

    源码目录与 Claude Code 缓存副本里目录结构一致，因此两种方式都能读到；
    User-Agent 只是标识，读不到时兜底 unknown，不影响请求与鉴权。
    """
    manifest = os.path.join(
        os.path.dirname(os.path.abspath(__file__)),
        "..", ".claude-plugin", "plugin.json")
    try:
        with open(manifest, "r", encoding="utf-8") as fh:
            value = json.load(fh).get("version")
        return str(value) if value else "unknown"
    except (OSError, ValueError, TypeError):
        return "unknown"


BASE_URL = os.environ.get("QA_BASE_URL", "").strip()
ALLOWED_HOSTS = [h.strip().lower() for h in os.environ.get("QA_ALLOWED_HOSTS", "").split(",") if h.strip()]
TOKEN = os.environ.get("QA_TOKEN", "")
# header key 由用户随 token 一并提供，插件不预设、不猜测、不改写
AUTH_HEADER = os.environ.get("QA_AUTH_HEADER", "").strip()
# 默认原样注入；仅用户明确设置 QA_TOKEN_PREFIX 时才加前缀
TOKEN_PREFIX = os.environ.get("QA_TOKEN_PREFIX", "")
TIMEOUT = env_int("QA_TIMEOUT", 5, 1, 30)
MAX_CONCURRENCY = env_int("QA_MAX_CONCURRENCY", 5, 1, 10)
TOTAL_TIMEOUT = env_int("QA_TOTAL_TIMEOUT", 120, 10, 600)
MAX_5XX = env_int("QA_MAX_CONSECUTIVE_5XX", 5, 1, 20)
ALLOW_MUTATING = os.environ.get("QA_ALLOW_MUTATING", "false").lower() == "true"
MAX_BODY_CHARS = 2000

PRODUCTION_TOKENS = ("prod", "production", "online", "live", "real")
FORBIDDEN_HOSTS = ("metadata.google.internal", "169.254.169.254")
READ_ONLY_METHODS = ("GET", "HEAD", "OPTIONS")
MUTATING_METHODS = ("POST", "PUT", "PATCH", "DELETE")

SENSITIVE_KEY_RE = re.compile(
    r"(password|passwd|pwd|secret|token|ak|sk|access[_-]?key|private[_-]?key|"
    r"authorization|cookie|id[_-]?card|phone|mobile|bank[_-]?card)", re.IGNORECASE)
SENSITIVE_VALUE_RE = re.compile(
    r"(Bearer\s+)[A-Za-z0-9._\-]+|"
    r"(\d{17}[\dXx])|"                      # 身份证
    r"(1[3-9]\d{9})|"                       # 手机号
    r"(\d{16,19})", re.IGNORECASE)           # 银行卡/长数字


class GuardError(Exception):
    """配置或白名单校验失败。"""


def die_config(message):
    sys.stderr.write("配置/白名单校验失败：%s\n" % message)
    sys.exit(2)


# ---------------------------------------------------------------- 脱敏

def mask(value):
    text = str(value)
    if len(text) <= 4:
        return "****"
    return text[:2] + "****" + text[-4:]


def redact(text):
    if text is None:
        return ""
    text = str(text)
    # 1) 键值形态：把 "password": "xxx" / password=xxx 的值换成掩码
    text = re.sub(
        r"(?i)([\"']?(?:password|passwd|pwd|secret|token|access[_-]?key|private[_-]?key|"
        r"authorization|cookie|id[_-]?card|phone|mobile|bank[_-]?card)[\"']?\s*[:=]\s*)"
        r"([\"']?)([^\"',}&\s]+)([\"']?)",
        lambda m: m.group(1) + m.group(2) + mask(m.group(3)) + m.group(4),
        text)
    # 2) Bearer / 证件 / 手机号 / 长数字
    text = SENSITIVE_VALUE_RE.sub(
        lambda m: (m.group(1) + mask(m.group(0)[len(m.group(1)):])) if m.group(1)
        else mask(m.group(0)), text)
    # 3) 本次会话的 token 原文（若出现在响应中）
    if TOKEN and TOKEN in text:
        text = text.replace(TOKEN, mask(TOKEN))
    return text[:MAX_BODY_CHARS]


def safe_params(params):
    if not isinstance(params, dict):
        return {}
    out = {}
    for key, value in params.items():
        out[str(key)] = mask(value) if SENSITIVE_KEY_RE.search(str(key)) else value
    return out


# ---------------------------------------------------------------- 地址校验

def check_base_url():
    if not BASE_URL:
        raise GuardError("缺少 QA_BASE_URL")
    try:
        parsed = urllib.parse.urlsplit(BASE_URL)
    except ValueError as exc:
        raise GuardError("URL 解析失败：%s" % exc)
    if parsed.scheme not in ("http", "https"):
        raise GuardError("只允许 http/https 协议")
    host = (parsed.hostname or "").lower()
    if not host:
        raise GuardError("无法解析主机名")
    if host in FORBIDDEN_HOSTS or host in ("localhost", "127.0.0.1", "::1"):
        raise GuardError("拒绝环回地址与云元数据地址")
    if any(token in host for token in PRODUCTION_TOKENS):
        raise GuardError("目标命中生产环境特征，动态部分必须终止")
    if not ALLOWED_HOSTS:
        raise GuardError("缺少 QA_ALLOWED_HOSTS，必须由用户显式提供允许列表")
    allowed = False
    for item in ALLOWED_HOSTS:
        if host == item or host.endswith("." + item):
            allowed = True
            break
    if not allowed:
        raise GuardError("目标主机不在用户允许列表内")
    try:
        port = parsed.port or (443 if parsed.scheme == "https" else 80)
        infos = socket.getaddrinfo(host, port)
        ips = {info[4][0] for info in infos}
    except (socket.gaierror, OSError, ValueError) as exc:
        raise GuardError("地址解析失败：%s" % exc)
    for raw in ips:
        addr = ipaddress.ip_address(raw)
        if addr.is_loopback or addr.is_link_local or addr.is_multicast or addr.is_reserved:
            raise GuardError("解析到不允许的地址类型：%s" % raw)
        if str(addr) == "169.254.169.254":
            raise GuardError("拒绝云元数据地址")
    return parsed, host, sorted(ips)


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None  # 关闭自动重定向，避免绕过白名单


# ---------------------------------------------------------------- 断言

def evaluate_assertions(assertions, status_code, body_text):
    results = []
    for raw in assertions or []:
        expr = str(raw).strip()
        ok = False
        m = re.match(r"^http_status\s*==\s*(\d{3})$", expr)
        if m:
            ok = status_code == int(m.group(1))
        else:
            m = re.match(r"^code\s*==\s*(\S+)$", expr)
            if m:
                pattern = r'"code"\s*:\s*"%s"' % re.escape(m.group(1))
                ok = re.search(pattern, body_text) is not None or m.group(1) in body_text
            else:
                m = re.match(r"^(not\s+)?body_contains\s+(.+)$", expr)
                if m:
                    found = m.group(2).strip() in body_text
                    ok = (not found) if m.group(1) else found
                else:
                    results.append({"assertion": expr, "result": "未识别（由编排复核）"})
                    continue
        results.append({"assertion": expr, "result": "通过" if ok else "失败"})
    return results


# ---------------------------------------------------------------- 单条执行

def run_case(case, base_parsed, host, started, state):
    cid = str(case.get("id", "unknown"))
    group = str(case.get("group", "-"))
    method = str(case.get("method", "GET")).upper()
    endpoint = str(case.get("endpoint", "/"))
    mutating = bool(case.get("mutating", False)) or method in MUTATING_METHODS

    base = {
        "id": cid, "group": group, "title": str(case.get("title", "")),
        "endpoint": endpoint, "method": method,
        "params": safe_params(case.get("params")),
        "mutating": mutating, "elapsed_ms": 0,
        "assertions_result": [], "result_digest": "", "errors": [],
    }

    if time.monotonic() - started > TOTAL_TIMEOUT:
        base["status"] = "未执行（熔断或总时长超限，已执行结果见清单）"
        return base
    if state.get("aborted"):
        base["status"] = "未执行（连续 5xx 熔断）"
        return base
    if mutating and (not ALLOW_MUTATING or not case.get("confirmed", False)):
        base["status"] = "未执行（用户未授权写操作）"
        return base
    if method not in READ_ONLY_METHODS + MUTATING_METHODS:
        base["status"] = "未执行（方法不在白名单）"
        return base
    if not endpoint.startswith("/") or ".." in endpoint or "://" in endpoint or "@" in endpoint:
        base["status"] = "未执行（路径校验失败）"
        return base
    if any(ch in endpoint for ch in ("\r", "\n")):
        base["status"] = "未执行（路径含非法字符）"
        return base

    params = case.get("params") if isinstance(case.get("params"), dict) else {}
    ep = urllib.parse.urlsplit(endpoint)
    # endpoint 已是相对路径（上面校验过）；合并其自带 query 与 params
    merged = urllib.parse.parse_qsl(ep.query, keep_blank_values=True) + list(params.items())
    url = urllib.parse.urlunsplit((base_parsed.scheme, base_parsed.netloc, ep.path,
                                   urllib.parse.urlencode(merged, doseq=True), ""))

    headers = {"Accept": "application/json", "User-Agent": "java-qa-guard/" + plugin_version()}
    body_bytes = None
    if method in MUTATING_METHODS and params:
        body_bytes = json.dumps(params, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json; charset=utf-8"

    req = urllib.request.Request(url, data=body_bytes, headers=headers, method=method)
    if TOKEN:
        # main() 已前置校验 AUTH_HEADER 存在；此处原样注入，不掩码、不换 key、不自动加前缀
        # （token 自带 Bearer / Basic 时不重复添加；仅 QA_TOKEN_PREFIX 明确设置时才加）
        value = TOKEN
        if TOKEN_PREFIX and not TOKEN.lower().startswith(("bearer ", "basic ")):
            value = TOKEN_PREFIX + TOKEN
        # 直接写 req.headers，绕过 Request.add_header() 的 key.capitalize()，
        # 保证用户提供的 header key（如 x-access-token）原样不被改写
        req.headers[AUTH_HEADER] = value
    opener = urllib.request.build_opener(NoRedirect)
    t0 = time.monotonic()
    try:
        with opener.open(req, timeout=TIMEOUT) as resp:
            status_code = resp.status
            raw = resp.read(MAX_BODY_CHARS * 4).decode("utf-8", errors="replace")
    except urllib.error.HTTPError as exc:
        status_code = exc.code
        try:
            raw = exc.read(MAX_BODY_CHARS * 4).decode("utf-8", errors="replace")
        except Exception:
            raw = ""
    except Exception as exc:  # 超时、连接拒绝等
        base["status"] = "未执行（请求异常：%s）" % type(exc).__name__
        base["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
        return base

    base["elapsed_ms"] = int((time.monotonic() - t0) * 1000)
    body_text = redact(raw)
    base["http_status"] = status_code
    base["result_digest"] = body_text
    base["assertions_result"] = evaluate_assertions(case.get("assertions"), status_code, body_text)

    with state["lock"]:
        if status_code >= 500:
            state["consecutive_5xx"] += 1
            if state["consecutive_5xx"] >= MAX_5XX:
                state["aborted"] = True
        else:
            state["consecutive_5xx"] = 0

    failed = [a for a in base["assertions_result"] if a["result"] == "失败"]
    if failed:
        base["status"] = "已执行-失败"
        base["errors"] = ["断言失败：%s" % a["assertion"] for a in failed]
    elif status_code >= 400:
        base["status"] = "已执行-失败"
        base["errors"] = ["HTTP %s" % status_code]
    elif 300 <= status_code < 400:
        base["status"] = "已执行-失败"
        base["errors"] = ["重定向被阻止（白名单保护，未跟随），HTTP %s" % status_code]
    else:
        base["status"] = "已执行-通过"
    return base


# ---------------------------------------------------------------- 主流程

def main():
    try:
        base_parsed, host, resolved_ips = check_base_url()
    except GuardError as exc:
        die_config(str(exc))
    # 提供了 token 就必须有用户随 token 一并提供、原样使用的 header key，不猜不默认
    if TOKEN and not AUTH_HEADER:
        die_config("提供了 QA_TOKEN 但缺少 QA_AUTH_HEADER（header key 由用户随 token 一并提供）")

    try:
        payload = json.load(sys.stdin)
    except (ValueError, TypeError) as exc:
        die_config("stdin 不是合法 JSON：%s" % exc)
    cases = payload.get("cases", []) if isinstance(payload, dict) else payload
    if not isinstance(cases, list) or not cases:
        die_config("用例列表为空")
    cases = [c for c in cases if isinstance(c, dict)]
    if not cases:
        die_config("用例列表中无合法用例对象")

    started = time.monotonic()
    state = {"consecutive_5xx": 0, "aborted": False, "lock": threading.Lock()}
    results = []
    with ThreadPoolExecutor(max_workers=MAX_CONCURRENCY) as pool:
        futures = [pool.submit(run_case, c, base_parsed, host, started, state) for c in cases]
        for future in as_completed(futures):
            results.append(future.result())

    results.sort(key=lambda r: r.get("id", ""))
    for item in results:
        sys.stdout.write(json.dumps(item, ensure_ascii=False) + "\n")

    counts = {}
    for item in results:
        key = item.get("status", "未知")
        counts[key] = counts.get(key, 0) + 1
    summary = {
        "type": "summary", "total": len(results), "counts": counts,
        "elapsed_ms": int((time.monotonic() - started) * 1000),
        "token_injected": bool(TOKEN),
        "auth_header": AUTH_HEADER,  # 只回显 key 名，不回显 token
        "allowed_host": host, "resolved_ips": resolved_ips,
        "aborted": state["aborted"],
        "note": "已对解析 IP 做校验；标准库发起请求时会再次解析 DNS，严格防 DNS rebinding 请固定 hosts。",
    }
    sys.stdout.write(json.dumps(summary, ensure_ascii=False) + "\n")
    sys.exit(3 if state["aborted"] or (time.monotonic() - started) > TOTAL_TIMEOUT else 0)


if __name__ == "__main__":
    main()
