#!/usr/bin/env python3
"""Unofficial PeanutMap API CLI.

Zero third-party dependencies. Reads PEANUTMAP_API_KEY from the environment,
never from arguments, URLs, or stdin echo. Does not retry paid queries.
"""

from __future__ import annotations

import argparse
import ipaddress
import json
import os
import re
import sys
import urllib.error
import urllib.request
from datetime import datetime

DEFAULT_BASE_URL = "https://api.peanutmap.org"
TIME_RANGES = ("1m", "6m", "1y", "custom")
API_PREFIX = "/api/v1"

ENDPOINTS = {
    "userinfo": ("GET", "/userinfo"),
    "policy": ("GET", "/search/policy"),
    "search": ("POST", "/search/data"),
    "batch": ("POST", "/search/batch"),
    "rank": ("POST", "/search/rank"),
    "history": ("POST", "/search/history"),
    "ip-info": ("POST", "/ip/info"),
    "ip-ports": ("POST", "/ip/port"),
    "ip-domains": ("POST", "/ip/domain"),
    "ip-stats": ("POST", "/ip/statistics"),
    "domain-records": ("POST", "/domain/record"),
    "domain-stats": ("POST", "/domain/statistics"),
}

EXIT_OK = 0
EXIT_USAGE = 2
EXIT_API = 3
EXIT_NETWORK = 4


class UsageError(Exception):
    """Client-side validation failure. Never sent to the server."""


def _utf8_len(value: str) -> int:
    return len(value.encode("utf-8"))


def check_sql_text(expr: str, field: str = "sql_text") -> str:
    if not isinstance(expr, str) or not expr.strip():
        raise UsageError(f"{field} must be a non-empty DSL expression")
    if _utf8_len(expr) > 4096:
        raise UsageError(f"{field} is {_utf8_len(expr)} bytes; maximum is 4096")
    return expr


def check_ip(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UsageError("ip must be a single IPv4 or IPv6 address")
    text = value.strip()
    if "/" in text:
        raise UsageError(
            "ip endpoints accept one address, not CIDR; "
            'for a range use: peanutmap.py search \'ip="203.0.113.0/24"\''
        )
    try:
        ipaddress.ip_address(text)
    except ValueError as exc:
        raise UsageError(f"ip is not a valid IPv4/IPv6 address: {text}") from exc
    return text


def check_domain(value: str) -> str:
    if not isinstance(value, str) or not value.strip():
        raise UsageError("domain must be an ASCII or punycode domain")
    text = value.strip().lower()
    if "://" in text or "/" in text:
        raise UsageError("domain must be a bare domain, not a URL")
    text = text.rstrip(".")
    if not text or len(text) > 253:
        raise UsageError("domain length must be 1-253 characters")
    if re.search(r"\s", text):
        raise UsageError("domain must not contain whitespace")
    return text


def check_port(value: int) -> int:
    if not 1 <= value <= 65535:
        raise UsageError(f"port must be 1-65535, got {value}")
    return value


def check_page(value: int, flag: str) -> int:
    if value < 1:
        raise UsageError(f"{flag} must be >= 1")
    return value


def check_page_size(value: int, flag: str) -> int:
    if not 1 <= value <= 100:
        raise UsageError(f"{flag} must be 1-100 (protocol maximum), got {value}")
    return value


def _parse_rfc3339(value: str, flag: str) -> tuple[str, datetime]:
    text = value.strip()
    candidate = text[:-1] + "+00:00" if text.endswith(("Z", "z")) else text
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError as exc:
        raise UsageError(f"{flag} must be an RFC3339 timestamp with a timezone: {text}") from exc
    if parsed.tzinfo is None:
        raise UsageError(f"{flag} must include a timezone offset or Z: {text}")
    return text, parsed


def apply_time_range(body: dict, args: argparse.Namespace) -> None:
    tr = getattr(args, "time_range", None)
    start = getattr(args, "start", None)
    end = getattr(args, "end", None)
    if tr is None:
        if start or end:
            raise UsageError("--from/--to are only valid together with --time-range custom")
        return
    if tr not in TIME_RANGES:
        raise UsageError(f"--time-range must be one of {', '.join(TIME_RANGES)}")
    body["time_range"] = tr
    if tr == "custom":
        if not (start and end):
            raise UsageError("--time-range custom requires both --from and --to")
        from_ts, from_dt = _parse_rfc3339(start, "--from")
        to_ts, to_dt = _parse_rfc3339(end, "--to")
        if from_dt >= to_dt:
            raise UsageError("--from must be earlier than --to")
        body["from"] = from_ts
        body["to"] = to_ts
    elif start or end:
        raise UsageError("--from/--to are only valid with --time-range custom")


def build_request(args: argparse.Namespace) -> tuple[str, str, dict]:
    """Return (method, path, body)."""
    method, path = ENDPOINTS[args.command]
    body: dict = {}

    if args.command == "userinfo" or args.command == "policy":
        return method, path, body

    if args.command == "search":
        body["sql_text"] = check_sql_text(args.expr)
        body["page"] = check_page(args.page, "--page")
        body["page_size"] = check_page_size(args.page_size, "--page-size")
        apply_time_range(body, args)

    elif args.command == "batch":
        exprs = [check_sql_text(e, f"sql_list[{i}]") for i, e in enumerate(args.exprs)]
        if not exprs:
            raise UsageError("batch needs at least one expression")
        if len(exprs) > 1000:
            raise UsageError(f"batch accepts at most 1000 expressions, got {len(exprs)}")
        body["sql_list"] = exprs
        body["page"] = check_page(args.page, "--page")
        body["page_size"] = check_page_size(args.page_size, "--page-size")
        apply_time_range(body, args)

    elif args.command == "rank":
        if bool(args.expr) == bool(args.union):
            raise UsageError("rank takes exactly one of --expr or --union")
        if args.expr:
            body["sql_text"] = check_sql_text(args.expr)
        else:
            exprs = [check_sql_text(e, f"sql_list[{i}]") for i, e in enumerate(args.union)]
            if len(exprs) > 1000:
                raise UsageError(f"rank accepts at most 1000 union expressions, got {len(exprs)}")
            body["sql_list"] = exprs
        apply_time_range(body, args)

    elif args.command == "history":
        body["ip"] = check_ip(args.ip)
        body["port"] = check_port(args.port)
        if args.host:
            body["host"] = args.host
        if args.protocol:
            body["protocol"] = args.protocol
        body["page"] = check_page(args.page, "--page")
        body["pageSize"] = check_page_size(args.page_size, "--page-size")
        apply_time_range(body, args)

    elif args.command == "ip-info":
        body["ip"] = check_ip(args.ip)
        apply_time_range(body, args)

    elif args.command == "ip-ports":
        body["ip"] = check_ip(args.ip)
        body["page"] = check_page(args.page, "--page")
        body["pageSize"] = check_page_size(args.page_size, "--page-size")
        apply_time_range(body, args)

    elif args.command == "ip-domains":
        body["ip"] = check_ip(args.ip)
        body["pageSize"] = check_page_size(args.page_size, "--page-size")
        if args.cursor:
            body["cursor"] = args.cursor

    elif args.command == "ip-stats":
        body["ip"] = check_ip(args.ip)
        apply_time_range(body, args)

    elif args.command == "domain-records":
        body["domain"] = check_domain(args.domain)
        body["pageSize"] = check_page_size(args.page_size, "--page-size")
        if args.cursor:
            body["cursor"] = args.cursor

    elif args.command == "domain-stats":
        body["domain"] = check_domain(args.domain)

    else:  # pragma: no cover - argparse guards this
        raise UsageError(f"unknown command {args.command}")

    return method, path, body


def _pretty(raw: bytes) -> str:
    try:
        return json.dumps(json.loads(raw.decode("utf-8")), ensure_ascii=False, indent=2)
    except (UnicodeDecodeError, json.JSONDecodeError):
        return raw.decode("utf-8", "replace")


ERROR_HINTS = {
    400: "Fix field names, types, DSL, time range, or cursor before retrying.",
    401: "Check the Bearer header, key completeness, expiry, and revocation.",
    403: "Check key scopes, account status, and plan entitlements.",
    404: "Verify path and method against references/api-reference.md.",
    405: "Verify path and method against references/api-reference.md.",
    413: "Reduce the request body size.",
    415: "POST bodies must be JSON.",
    422: "Narrow the query or time range to the readable window.",
    429: "Rate limit vs exhausted quota is decided by error_code; honor Retry-After.",
    500: "Preserve requestId for support; assess settlement before retrying.",
    503: "Preserve requestId for support; assess settlement before retrying.",
}


def send(url: str, method: str, body: dict, api_key: str, timeout: float) -> tuple[int, bytes, dict]:
    data = None
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Accept": "application/json",
        "User-Agent": "peanutmap-skill/0.1",
    }
    if method == "POST":
        data = json.dumps(body, ensure_ascii=False).encode("utf-8")
        headers["Content-Type"] = "application/json"
    request = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as response:
            return response.status, response.read(), dict(response.headers)
    except urllib.error.HTTPError as exc:
        payload = exc.read()
        return exc.code, payload, dict(exc.headers or {}), exc.headers.get("Retry-After") if exc.headers else None
    except urllib.error.URLError as exc:
        raise ConnectionError(str(exc.reason)) from exc


def main(argv=None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    base_url = (
        getattr(args, "base_url", None) or os.environ.get("PEANUTMAP_API_BASE") or DEFAULT_BASE_URL
    ).rstrip("/")
    if not base_url.startswith(("http://", "https://")):
        print(f"error: --base-url must start with http:// or https://: {base_url}", file=sys.stderr)
        return EXIT_USAGE

    try:
        method, path, body = build_request(args)
    except UsageError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return EXIT_USAGE

    if args.command == "batch" and len(body.get("sql_list", [])) != len(set(body["sql_list"])):
        print("note: duplicate expressions are deduplicated server-side and billed once", file=sys.stderr)

    api_key = os.environ.get("PEANUTMAP_API_KEY", "").strip()
    if getattr(args, "dry_run", False):
        print(f"{method} {base_url}{API_PREFIX}{path}", file=sys.stderr)
        print("Authorization: Bearer <redacted>", file=sys.stderr)
        print(json.dumps(body, ensure_ascii=False, indent=2) if body else "(no body)")
        return EXIT_OK

    if not api_key:
        print("error: PEANUTMAP_API_KEY is not set", file=sys.stderr)
        return EXIT_USAGE

    try:
        status, raw, headers, *rest = send(
            f"{base_url}{API_PREFIX}{path}", method, body, api_key, getattr(args, "timeout", 30.0)
        )
    except ConnectionError as exc:
        print(f"error: network failure: {exc}", file=sys.stderr)
        print("note: a settled request may already have consumed quota; do not blind-retry", file=sys.stderr)
        return EXIT_NETWORK

    print(_pretty(raw))

    try:
        parsed = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError):
        parsed = None

    if status == 200 and isinstance(parsed, dict) and parsed.get("code") == 0:
        return EXIT_OK

    error_code = parsed.get("error_code") if isinstance(parsed, dict) else None
    request_id = parsed.get("requestId") if isinstance(parsed, dict) else None
    parts = [f"HTTP {status}"]
    if error_code:
        parts.append(f"error_code={error_code}")
    if request_id:
        parts.append(f"requestId={request_id}")
    retry_after = headers.get("Retry-After") if isinstance(headers, dict) else None
    if retry_after:
        parts.append(f"Retry-After={retry_after}")
    print(" ".join(parts), file=sys.stderr)
    hint = ERROR_HINTS.get(status)
    if hint:
        print(f"hint: {hint}", file=sys.stderr)
    return EXIT_API


def add_time_options(p: argparse.ArgumentParser) -> None:
    p.add_argument("--time-range", choices=TIME_RANGES, help="1m, 6m, 1y, or custom")
    p.add_argument("--from", dest="start", metavar="RFC3339", help="inclusive start; custom only")
    p.add_argument("--to", dest="end", metavar="RFC3339", help="exclusive end; custom only")


def build_parser() -> argparse.ArgumentParser:
    # Global options are attached to every subparser as well, so they may appear
    # before or after the command. SUPPRESS keeps one parsed value from being
    # overwritten by the other parser's default.
    common = argparse.ArgumentParser(add_help=False)
    common.add_argument(
        "--base-url", default=argparse.SUPPRESS,
        help=f"API origin; default {DEFAULT_BASE_URL} or $PEANUTMAP_API_BASE",
    )
    common.add_argument("--timeout", type=float, default=argparse.SUPPRESS, help="seconds; default 30")
    common.add_argument("--dry-run", action="store_true", default=argparse.SUPPRESS,
                        help="print the request without sending it")

    parser = argparse.ArgumentParser(
        prog="peanutmap.py",
        parents=[common],
        description="Unofficial PeanutMap REST CLI. Queries consume quota; this tool never retries.",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    sub.add_parser("userinfo", parents=[common], help="account and five quota dimensions (free metadata)")
    sub.add_parser("policy", parents=[common], help="result window and time policy (free metadata)")

    p = sub.add_parser("search", parents=[common], help="one DSL expression")
    p.add_argument("expr")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--page-size", type=int, default=10)
    add_time_options(p)

    p = sub.add_parser("batch", parents=[common], help="OR union of complete expressions")
    p.add_argument("exprs", nargs="+")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--page-size", type=int, default=10)
    add_time_options(p)

    p = sub.add_parser("rank", parents=[common], help="observation aggregations")
    p.add_argument("--expr", help="single DSL expression")
    p.add_argument("--union", nargs="+", metavar="EXPR", help="OR union of expressions")
    add_time_options(p)

    p = sub.add_parser("history", parents=[common], help="service observation history for one ip:port")
    p.add_argument("ip")
    p.add_argument("port", type=int)
    p.add_argument("--host")
    p.add_argument("--protocol")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--page-size", type=int, default=20)
    add_time_options(p)

    p = sub.add_parser("ip-info", parents=[common], help="latest observation for one IP")
    p.add_argument("ip")
    add_time_options(p)

    p = sub.add_parser("ip-ports", parents=[common], help="paginated IP service observations")
    p.add_argument("ip")
    p.add_argument("--page", type=int, default=1)
    p.add_argument("--page-size", type=int, default=20)
    add_time_options(p)

    p = sub.add_parser("ip-domains", parents=[common], help="domains currently associated with one IP (cursor)")
    p.add_argument("ip")
    p.add_argument("--page-size", type=int, default=20)
    p.add_argument("--cursor")

    p = sub.add_parser("ip-stats", parents=[common], help="IP observation count")
    p.add_argument("ip")
    add_time_options(p)

    p = sub.add_parser("domain-records", parents=[common], help="domain DNS observation history (cursor)")
    p.add_argument("domain")
    p.add_argument("--page-size", type=int, default=20)
    p.add_argument("--cursor")

    p = sub.add_parser("domain-stats", parents=[common], help="current DNS groups for one domain")
    p.add_argument("domain")

    return parser


if __name__ == "__main__":
    sys.exit(main())
