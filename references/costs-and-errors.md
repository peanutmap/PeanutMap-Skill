# Costs, quota, and errors

## Billing model

Every **successful** call (HTTP 200, `code: 0`) costs `api.request = 1` plus the endpoint's
business dimension — **including empty results**. Rejected requests release their reservation.

| Endpoint | Business dimension | Unit | Notes |
| --- | --- | --- | --- |
| `/userinfo`, `/search/policy` | none | — | free metadata, still rate limited |
| `/search/data` | `search.query` | requests | 1 per call |
| `/search/batch` | `search.batch` | expressions | 1 per distinct trimmed expression |
| `/search/rank` | `search.aggregate` | requests | 1 per call |
| `/search/history`, `/ip/info`, `/ip/port`, `/ip/domain`, `/domain/record` | `asset.detail` | requests | 1 per call |
| `/ip/statistics`, `/domain/statistics` | `search.aggregate` | requests | 1 per call |

So a `batch` of 30 distinct expressions costs `api.request=1` + `search.batch=30`. A
`search` costs 1+1. A `history` call costs 1+1. The `userinfo`/`policy` preflight is free but
counts against request-rate limits.

API quota is separate from Web result rows and from long-term credits/plan membership. Never
promise a price, quota, retention period, or batch limit from documentation — read `userinfo`,
`policy`, and <https://peanutmap.org/#/topUp/index>.

## Reading a UsageSnapshot

Query responses settle two dimensions inside `usage.items`; `userinfo` reports all five current
dimensions with `charged: 0`.

| Field | Meaning |
| --- | --- |
| `limit` | period allowance; `null` when unlimited |
| `adjustment` | signed plan bonus/penalty |
| `charged` | what this call settled (0 on userinfo) |
| `used` | cumulative consumed units in the period |
| `reserved` | in-flight reservations |
| `remaining` | `limit + adjustment - used - reserved`; `null` when unlimited |
| `unlimited` | true when the dimension is uncapped |

`remaining` is the only number to trust for "how much is left". Do not subtract `charged` from
`limit` yourself.

Live-verified quirk (2026-12-08): the first paid call on an account showed `used` +2 while
`charged` 1; the next call showed +1. Treat a single `used` delta as unreliable for per-call cost —
use `charged`, and re-read `userinfo` for the authoritative balance.

## Result window

- `total` is the total matching observations; `accessible_total` is what the plan lets you page;
  `result_window` (from `policy.max_results`) is the pageable window. Live example: `total`
  7,588,528 vs `accessible_total` 10,000 vs `result_window` 10,000.
- Page only within the window. Never claim to have enumerated all matches when `total` exceeds
  `accessible_total`.
- Counts are observation counts, not unique IPs or machines. Deduplicate before calling them
  hosts.

## No idempotency

`X-Request-ID` is a trace header, not an idempotency key, and the API offers no free retry. A
client timeout or disconnect after settlement may already have consumed quota; retrying is a new
paid call. Therefore:

- The CLI never retries.
- Do not auto-retry paid queries. Bound any user-approved retry to one attempt, with a delay, and
  re-check `userinfo` first.
- For `RATE_LIMITED`, honor `Retry-After`. For `QUOTA_EXCEEDED`, do not retry — report the
  exhausted dimension and stop.
- For 500/503, keep `requestId`, tell the user settlement is uncertain, and let them decide.

## Errors

Errors use a real HTTP status plus `error_code`, `requestId`, and sometimes `retry_after` /
`Retry-After`. Receiving JSON does not mean success; check `code == 0`.

| HTTP | Typical `error_code` | Action |
| --- | --- | --- |
| 400 | `INVALID_ARGUMENT` | Fix field names, types, DSL, time range, or cursor; do not resend unchanged |
| 401 | `INVALID_API_KEY` | Check Bearer header, key completeness, expiry, revocation |
| 403 | `ACCESS_DENIED`, `SCOPE_DENIED`, `PLAN_LIMIT`, `FEATURE_DISABLED`, `ORIGIN_DENIED` | Check key scope, account status, plan entitlement; one cause does not imply another |
| 404 / 405 | `NOT_FOUND`, `METHOD_NOT_ALLOWED` | Fix path/method from the endpoint table |
| 413 | `PAYLOAD_TOO_LARGE` | Shrink the body (fewer/longer expressions) |
| 415 | `UNSUPPORTED_MEDIA_TYPE` | Send `Content-Type: application/json` |
| 422 | `QUERY_TOO_BROAD`, `POLICY_CHANGED` | Narrow the query or time range to the readable window |
| 429 | `RATE_LIMITED`, `QUOTA_EXCEEDED` | Distinguish by `error_code`; honor `Retry-After`; never retry quota exhaustion |
| 500 / 503 | `INTERNAL_ERROR`, `SERVICE_UNAVAILABLE` | Keep `requestId`, assess settlement, avoid blind retry |

`msg` is human-readable and may change; switch on `error_code`, not on message text.

## CLI exit codes

| Code | Meaning |
| --- | --- |
| 0 | HTTP 200 and `code: 0` |
| 2 | Client/usage error; nothing was sent (bad flag, invalid IP/CIDR, missing key, bad time range) |
| 3 | API rejected the call; the body is printed and `requestId` is on stderr |
| 4 | Network failure; settlement unknown — do not blind-retry |

## Support

`support@peanutmap.org` with request time, redacted request, HTTP status, and `requestId`.
Never include the API key, full headers, or unredacted asset content in a report.
