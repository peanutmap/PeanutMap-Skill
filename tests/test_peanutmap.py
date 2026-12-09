#!/usr/bin/env python3
"""Offline tests for scripts/peanutmap.py against a local mock server."""

from __future__ import annotations

import importlib.util
import io
import json
import os
import sys
import threading
import unittest
from contextlib import redirect_stderr, redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "peanutmap.py"
spec = importlib.util.spec_from_file_location("peanutmap_cli", SCRIPT)
cli = importlib.util.module_from_spec(spec)
assert spec.loader
spec.loader.exec_module(cli)


class MockState:
    def __init__(self) -> None:
        self.requests = []
        self.status = 200
        self.body = {"code": 0, "msg": "ok", "requestId": "rid-test", "list": [], "data": {}, "usage": {}}


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # silence test output
        pass

    def _respond(self):
        length = int(self.headers.get("Content-Length") or 0)
        payload = self.rfile.read(length) if length else b""
        state.requests.append(
            {
                "method": self.command,
                "path": self.path,
                "headers": dict(self.headers),
                "body": json.loads(payload) if payload else None,
            }
        )
        raw = json.dumps(state.body).encode()
        self.send_response(state.status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("X-Request-ID", "rid-test")
        if state.status == 429:
            self.send_header("Retry-After", "7")
        self.end_headers()
        self.wfile.write(raw)

    do_GET = _respond
    do_POST = _respond


state = MockState()
server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
thread = threading.Thread(target=server.serve_forever, daemon=True)
thread.start()
BASE = f"http://127.0.0.1:{server.server_address[1]}"


def run(argv, key="test-key"):
    out, err = io.StringIO(), io.StringIO()
    if key is None:
        os.environ.pop("PEANUTMAP_API_KEY", None)
    else:
        os.environ["PEANUTMAP_API_KEY"] = key
    os.environ["PEANUTMAP_API_BASE"] = BASE
    with redirect_stdout(out), redirect_stderr(err):
        code = cli.main(["--base-url", BASE, *argv])
    return code, out.getvalue(), err.getvalue()


class CliTests(unittest.TestCase):
    def setUp(self):
        state.requests.clear()
        state.status = 200
        state.body = {"code": 0, "msg": "ok", "requestId": "rid-test", "list": [], "data": {}, "usage": {}}

    def last(self):
        self.assertEqual(len(state.requests), 1, state.requests)
        return state.requests[0]

    def test_userinfo_get(self):
        code, _, _ = run(["userinfo"])
        self.assertEqual(code, 0)
        req = self.last()
        self.assertEqual(req["method"], "GET")
        self.assertEqual(req["path"], "/api/v1/userinfo")
        self.assertEqual(req["headers"]["Authorization"], "Bearer test-key")
        self.assertIsNone(req["body"])

    def test_policy_get(self):
        code, _, _ = run(["policy"])
        self.assertEqual(code, 0)
        self.assertEqual(self.last()["path"], "/api/v1/search/policy")

    def test_search_payload(self):
        code, out, _ = run(["search", 'ip="203.0.113.10" && port="443"', "--page", "2", "--page-size", "5"])
        self.assertEqual(code, 0)
        req = self.last()
        self.assertEqual(req["path"], "/api/v1/search/data")
        self.assertEqual(
            req["body"],
            {"sql_text": 'ip="203.0.113.10" && port="443"', "page": 2, "page_size": 5},
        )
        self.assertIn('"code": 0', out)

    def test_search_custom_time(self):
        code, _, _ = run(
            [
                "search",
                "port=\"443\"",
                "--time-range",
                "custom",
                "--from",
                "2026-12-01T00:00:00Z",
                "--to",
                "2026-12-02T00:00:00+08:00",
            ]
        )
        self.assertEqual(code, 0)
        body = self.last()["body"]
        self.assertEqual(body["time_range"], "custom")
        self.assertEqual(body["from"], "2026-12-01T00:00:00Z")
        self.assertEqual(body["to"], "2026-12-02T00:00:00+08:00")

    def test_from_without_custom_rejected(self):
        code, _, err = run(["search", 'port="443"', "--from", "2026-12-01T00:00:00Z"])
        self.assertEqual(code, 2)
        self.assertIn("custom", err)
        self.assertEqual(state.requests, [])

    def test_custom_missing_to_rejected(self):
        code, _, err = run(["search", 'port="443"', "--time-range", "custom", "--from", "2026-12-01T00:00:00Z"])
        self.assertEqual(code, 2)
        self.assertIn("--to", err)

    def test_naive_timestamp_rejected(self):
        code, _, err = run(
            ["search", 'port="443"', "--time-range", "custom", "--from", "2026-12-01T00:00:00", "--to", "2026-12-02T00:00:00Z"]
        )
        self.assertEqual(code, 2)
        self.assertIn("timezone", err)

    def test_batch_payload_and_duplicate_note(self):
        code, _, err = run(["batch", "port=\"443\"", " port=\"80\" ", "port=\"443\""])
        self.assertEqual(code, 0)
        self.assertEqual(self.last()["body"]["sql_list"], ['port="443"', ' port="80" ', 'port="443"'])
        self.assertIn("deduplicated", err)

    def test_rank_needs_exactly_one(self):
        code, _, err = run(["rank", "--expr", 'port="443"', "--union", "port=\"80\""])
        self.assertEqual(code, 2)
        self.assertIn("exactly one", err)
        self.assertEqual(state.requests, [])

    def test_rank_union(self):
        code, _, _ = run(["rank", "--union", "port=\"443\"", "port=\"80\""])
        self.assertEqual(code, 0)
        self.assertEqual(self.last()["body"], {"sql_list": ["port=\"443\"", "port=\"80\""]})

    def test_history_payload(self):
        code, _, _ = run(["history", "203.0.113.10", "443", "--host", "a.example.com", "--protocol", "https", "--page-size", "20"])
        self.assertEqual(code, 0)
        self.assertEqual(
            self.last()["body"],
            {"ip": "203.0.113.10", "port": 443, "host": "a.example.com", "protocol": "https", "page": 1, "pageSize": 20},
        )

    def test_ip_domains_cursor(self):
        code, _, _ = run(["ip-domains", "203.0.113.10", "--page-size", "50", "--cursor", "abc"])
        self.assertEqual(code, 0)
        self.assertEqual(self.last()["body"], {"ip": "203.0.113.10", "pageSize": 50, "cursor": "abc"})

    def test_domain_normalized(self):
        code, _, _ = run(["domain-records", "Example.COM."])
        self.assertEqual(code, 0)
        self.assertEqual(self.last()["body"], {"domain": "example.com", "pageSize": 20})

    def test_domain_url_rejected(self):
        code, _, err = run(["domain-stats", "https://example.com/x"])
        self.assertEqual(code, 2)
        self.assertIn("bare domain", err)

    def test_cidr_rejected_with_dsl_hint(self):
        code, _, err = run(["ip-info", "203.0.113.0/24"])
        self.assertEqual(code, 2)
        self.assertIn("search", err)
        self.assertEqual(state.requests, [])

    def test_pagesize_over_100_rejected(self):
        code, _, err = run(["search", 'port="443"', "--page-size", "101"])
        self.assertEqual(code, 2)
        self.assertIn("100", err)

    def test_dry_run_sends_nothing(self):
        code, out, err = run(["search", 'port="443"', "--dry-run"])
        self.assertEqual(code, 0)
        self.assertEqual(state.requests, [])
        self.assertIn("/api/v1/search/data", err)
        self.assertIn("redacted", err)
        self.assertIn('"sql_text"', out)
        self.assertNotIn("test-key", err + out)

    def test_missing_key(self):
        code, _, err = run(["userinfo"], key=None)
        self.assertEqual(code, 2)
        self.assertIn("PEANUTMAP_API_KEY", err)
        self.assertEqual(state.requests, [])

    def test_api_error_exit_and_body(self):
        state.status = 429
        state.body = {"code": 429, "msg": "slow down", "requestId": "rid-429", "error_code": "RATE_LIMITED"}
        code, out, err = run(["search", 'port="443"'])
        self.assertEqual(code, 3)
        payload = json.loads(out)
        self.assertEqual(payload["error_code"], "RATE_LIMITED")
        self.assertIn("HTTP 429", err)
        self.assertIn("requestId=rid-429", err)
        self.assertIn("Retry-After=7", err)

    def test_http_200_with_error_code_is_failure(self):
        state.body = {"code": 422, "msg": "too broad", "requestId": "rid-422", "error_code": "QUERY_TOO_BROAD"}
        code, _, err = run(["search", 'port="443"'])
        self.assertEqual(code, 3)
        self.assertIn("QUERY_TOO_BROAD", err)


if __name__ == "__main__":
    try:
        unittest.main(verbosity=2)
    finally:
        server.shutdown()
