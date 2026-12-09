# PeanutMap Skill

[English](README.md) | [简体中文](README.zh-CN.md)

An unofficial, agent-loadable Skill based on the official [PeanutMap Agent Guide](https://peanutmap.org/agent.md), bundled with a zero-dependency query CLI.

> **Unofficial:** PeanutMap has not published an official Skill, MCP server, SDK, or CLI. This project is an independent wrapper around the publicly available REST API documentation. Do not claim official affiliation, and do not invent package names, discovery endpoints, or tools.

## Directory Structure

```text
peanutmap/
├── SKILL.md                    # Agent entry point: rules, workflows, costs, and interpretation boundaries
├── references/
│   ├── api-reference.md        # Endpoints and request/response schemas (OpenAPI 3.0.3 + verified corrections)
│   ├── dsl.md                  # DSL syntax, fields, limitations, and query modes
│   └── costs-and-errors.md     # Quota model, error codes, and retry guidance
├── scripts/
│   └── peanutmap.py            # Query CLI (Python standard library only; no retries; API key from environment only)
└── tests/
    └── test_peanutmap.py       # Offline tests using a local mock server (20 test cases)
```

## Installation

This Skill is not automatically installed globally. Choose one of the following methods when you want to enable it.

**Option 1: Copy**

```bash
cp -R peanutmap ~/.codex/skills/peanutmap
```

**Option 2: Symbolic link**

```bash
ln -s "$PWD/peanutmap" ~/.codex/skills/peanutmap
```

To verify installation, start a new session and check whether `peanutmap` appears in the available Skill list.

## Configuration

The CLI accepts the API key exclusively through an environment variable. It does not accept the key through command-line arguments, URLs, or files.

```bash
read -r -s -p 'PeanutMap API Key: ' PEANUTMAP_API_KEY; printf '\n'; export PEANUTMAP_API_KEY
```

Create an API key at:

[PeanutMap Account Settings](https://peanutmap.org/#/account/personalcenter?tab=7)

Important notes:

- A newly generated key is displayed only once. If its length looks unusual, verify that it was copied completely. The observed format is 68 characters: `buk_` followed by 64 hexadecimal characters.
- Use the minimum required scopes.
- `userinfo` and `search/policy` are free endpoints, but they are still subject to rate limits.
- Never paste API keys into chats, URLs, logs, screenshots, or repositories.
- No project file stores the API key.

## Quick Start

Check API key validity and inspect the five quota dimensions:

```bash
python3 scripts/peanutmap.py userinfo
```

Inspect the result window and time policy:

```bash
python3 scripts/peanutmap.py policy
```

Run a search:

```bash
python3 scripts/peanutmap.py search 'ip="203.0.113.10" && port="443"' --page-size 1
```

Preview a request without consuming quota:

```bash
python3 scripts/peanutmap.py search 'port="443"' --dry-run
```

### Exit Codes

| Exit Code | Meaning |
|---|---|
| `0` | Success |
| `2` | Local argument error; no request was sent |
| `3` | API rejection; response body is still printed |
| `4` | Network failure |

## Local Tests

Run the offline test suite:

```bash
python3 -m unittest discover -s tests -v
```

Tests use a local HTTP mock server. They verify:

- Request paths for each subcommand.
- Field names, including `page_size` vs. `pageSize`.
- Time parameters.
- Cursor forwarding.
- Missing API key handling.
- HTTP 429 error mapping.
- Dry-run behavior without sending requests.

The tests do not require a real API key and do not consume PeanutMap quota.

## Verified API Behavior (2026-12-08)

The following observations were verified against the live API using a user-provided test key.

Total usage during verification:

- `api.request`: 8
- `search.query`: 8
- Monthly quota: 1,000

| Call | Result |
|---|---|
| `userinfo` | `code: 0`; all five quota dimensions showed 1,000; quota period: `2026-12-01` to `2027-01-01` |
| `policy` | `max_results=10000`, `default_months=1`, `max_custom_days=366`, `version=1` |
| `search 'port="443"' --page-size 1 --time-range 1m` | Returned data; `total` was 7,588,528, while `accessible_total=result_window=10000` |
| Second `search` | `used` increased from 2 to 3; `charged=1`; `remaining` was consistent with `used` |
| `search 'body="dedecms"'` | Two `503 SERVICE_UNAVAILABLE` responses with message `本地ES连接失败或超时`; no quota was charged |
| `body="dedecms" && country="CN"` | `code: 0`; `total` was 153 |
| `body="dedecms" && port="80"` | `code: 0`; `total` was 120 |
| `body="dedecms.com"` | `code: 0`; `total` was 13 |

### Verified Differences

The following differences were identified and documented in the reference files.

**1. First charged request: `used` increased by 2**

For the first paid request, `used` increased by 2 while `charged` was 1. The second request returned to an increase of 1.

Therefore, a single `used` delta must not be treated as the unit price. Use `charged` and `remaining` when interpreting quota consumption.

**2. `body_contents[]` response schema differs from the public OpenAPI schema**

The observed response structure was:

```json
{
  "body_md5": "...",
  "body_sha256": "...",
  "bytes": 0,
  "hash_basis": "...",
  "host": "...",
  "primary": true,
  "url": "..."
}
```

The public OpenAPI schema describes:

```json
{
  "id": "...",
  "sha256": "...",
  "md5": "...",
  "text": "...",
  "status": "...",
  "primary": true,
  "truncated": false
}
```

The observed schema and official documentation are both recorded as reference material. No speculative compatibility mapping is implemented.

**3. `technology_evidence[]` structure**

The observed structure contains `{name}`.

`platform_labels[]` may be an empty array.

**4. `total` may greatly exceed the accessible result window**

Do not interpret `total` as the number of results that can actually be retrieved.

Use `accessible_total` and `result_window` to determine the accessible result range and limit conclusions accordingly.

## Maintenance

The official documentation may change. The `agent.md` file includes an Updated date.

Download the latest documentation:

```bash
curl -sSL https://peanutmap.org/agent.md -o /tmp/agent.md
```

```bash
curl -sSL https://peanutmap.org/api-guide.md -o /tmp/api-guide.md
```

```bash
curl -sSL https://docs.peanutmap.org/openapi.json -o /tmp/openapi.json
```

Compare the downloaded documents against the files in `references/` and update only differences that have been verified.

Schema fields should be confirmed against both the OpenAPI specification and observed API behavior. Do not add fields to the reference documentation based on a single source alone.

Before publishing an update:

1. Run the complete offline test suite.
2. Verify request construction using `--dry-run`.
3. Review all documented schema differences.
4. Ensure no API keys or other secrets are included in the repository.

## Disclaimer

This is an independent, unofficial project. It is not developed, maintained, endorsed, or distributed by PeanutMap.

All API behavior and quota observations are based on the documentation and testing records available at the time of verification. Actual API behavior, quotas, and service availability may change.