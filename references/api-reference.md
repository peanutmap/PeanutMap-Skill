# PeanutMap API reference (condensed from OpenAPI 3.0.3, verified 2026-12-08)

Origin: `https://api.peanutmap.org` ・ Prefix: `/api/v1` ・ Auth: `Authorization: Bearer <key>`
・ POST: `Content-Type: application/json`

Success means HTTP 200 **and** numeric `code: 0`. Every response carries `msg` and `requestId`.
Unknown request fields, explicit `null`, and wrong types are rejected.

## Endpoints

| Method | Path | Body | Scope / charge |
| --- | --- | --- | --- |
| GET | `/userinfo` | none | valid key; free metadata |
| GET | `/search/policy` | none | valid key; free metadata |
| POST | `/search/data` | `SearchRequest` | `search.query`; `api.request=1` + `search.query=1` |
| POST | `/search/batch` | `BatchRequest` | `search.batch`; `api.request=1` + one per distinct expression |
| POST | `/search/rank` | `RankRequest` | `search.aggregate`; `api.request=1` + `search.aggregate=1` |
| POST | `/search/history` | `HistoryRequest` | `asset.detail` |
| POST | `/ip/info` | `IPRequest` | `asset.detail` |
| POST | `/ip/port` | `PortsRequest` | `asset.detail` |
| POST | `/ip/domain` | `IPDomainsRequest` | `asset.detail` |
| POST | `/ip/statistics` | `IPRequest` | `search.aggregate` |
| POST | `/domain/record` | `DomainRecordsRequest` | `asset.detail` |
| POST | `/domain/statistics` | `DomainCurrentRequest` | `search.aggregate` |

`GET /health/live` needs no key and only checks process liveness. Readiness is internal.

## Request schemas

### SearchRequest (`/search/data`)

| Field | Type | Rules |
| --- | --- | --- |
| `sql_text` | string | required, 1-4096 bytes, ≤256 tokens, ≤12 nesting levels |
| `page` | integer | ≥1, default 1 |
| `page_size` | integer | 1-100, default 10; plan may be smaller |
| `time_range` | enum | `1m` `6m` `1y` `custom`; omitted = admin default |
| `from`, `to` | date-time | RFC3339 with timezone; `custom` only; `[from,to)` |

### BatchRequest (`/search/batch`)

`sql_list`: array of 1-1000 complete expressions (each ≤4096 bytes), plus `page`, `page_size`,
`time_range`, `from`, `to`. Server trims and deduplicates before OR-combining; billing counts
distinct expressions, so send merged expressions early.

### RankRequest (`/search/rank`)

Exactly one of `sql_text` or `sql_list`; no pagination fields; `time_range`/`from`/`to` allowed.
Breakdowns returned: `ip_country`, `ip_province`, `protocol_scheme`, `web_server`, `web_icon`,
`port`.

### HistoryRequest (`/search/history`)

`ip` (single IPv4/IPv6, required), `port` (1-65535, required), optional `host`, `protocol`,
`page`, `pageSize` (1-100, default 20), `time_range`/`from`/`to`.

### IPRequest (`/ip/info`, `/ip/statistics`)

`ip` required; `time_range`/`from`/`to`. No pagination.

### PortsRequest (`/ip/port`)

`ip` required; `page`, `pageSize` (1-100, default 20), `time_range`/`from`/`to`.

### IPDomainsRequest (`/ip/domain`)

`ip` required; `pageSize` (1-100, default 20); `cursor` (opaque, ≤253 chars). No time parameters,
no `page`, no `total` (always `null`).

### DomainRecordsRequest (`/domain/record`)

`domain` required (ASCII/punycode, 1-253 chars, lowercased, no trailing dot); `pageSize`;
`cursor`. No time parameters, no `page`, `total` always `null`.

### DomainCurrentRequest (`/domain/statistics`)

`domain` required, as above. No pagination, no time parameters.

## Response shapes

### Envelope (all responses)

```json
{"code": 0, "msg": "...", "requestId": "..."}
```

Error responses use a real HTTP status and:

```json
{"code": 400, "msg": "...", "requestId": "...", "error_code": "INVALID_ARGUMENT", "retry_after": 1}
```

### UsageSnapshot

`quota_scope` (`account`), `snapshot_at`, `consistency` (`transaction_snapshot`), `items[]`.

Query responses settle two dimensions; `userinfo` reports all five current dimensions with
`charged: 0`. Each item: `feature_code` (`api.request`, `search.query`, `search.batch`,
`search.aggregate`, `asset.detail`), `unit` (`requests`/`expressions`), `enabled`, `unlimited`,
`period_start`, `period_end`, `limit`, `adjustment`, `charged`, `used`, `reserved`, `remaining`.
Unlimited limits/remaining are `null`, not zero.

### UserInfoResponse

`data.user_id`, `data.username`, `data.nickname`, `data.usage` (UsageSnapshot, five items).

### QueryPolicyResponse

`data.max_results`, `data.default_months`, `data.max_custom_days`, `data.version`. Live values at
verification time: `10000 / 1 / 366 / 1`.

### SearchResponse

`usage`, `list[]` (each `{entry: AssetObservation}`), `total`, `accessible_total`,
`result_window`, `page`, `page_size`, `time_range`, `from`, `to`, `unit` (`observation`),
`consistency` (`live`).

### ServiceResponse (`/search/history`, `/ip/port`)

Same pagination block as SearchResponse; `list[]` items are bare `AssetObservation` objects, not
wrapped in `entry`. Do not assume one list shape.

### RankResponse

`usage`, `data.{ip_country, ip_province, protocol_scheme, web_server, web_icon, port}[]`, each item
`{entry: {key: count}}`.

### IPInfoResponse

`usage`, `data` with the latest observation fields (`observation_id`, `ip`, `port`, `transport`,
`protocol`, `scheme`, `host`, `title`, `observed_at`, geo fields, `organization`, `asn`/`ASN`,
`status_code`, `body`, `raw_header`, `banner`, `tcpdata`, TLS/certificate/favicon fields and
`*_status` markers). `total` is the observation count for the IP.

### IPDomainsResponse

`usage`, `list[]` `{name, domain, ip}`, `total` (always `null`), `hasMore`, `nextCursor`,
`semantics`.

### DomainRecordsResponse

`usage`, `list[]` (DNSAttempt), `total` (`null`), `hasMore`, `nextCursor`, `unit`
(`dns_observation`), `consistency` (`live`), `domain`.

DNSAttempt: `observation_id`, `domain`, `observed_at`, `source`, `scope`, `qtype`, `status`,
`records[]` (DNSRecord: `observation_id`, `domain`, `qtype`, `type`, `value`, `ip`, `ttl`).

### DomainCurrentResponse

`usage`, `data.domain`, `data.groups[]`, `data.semantics`, `data.whois_status` (`unavailable`),
`data.icp_status` (`unavailable`).

DNSGroup: `source`, `scope`, `qtype`, plus three separately-nullable members — `latest_attempt`,
`latest_definitive`, `latest_positive` — each shaped like DNSAttempt. Latest attempt ≠ current
state; failed attempts do not invalidate older positive records.

### IPStatisticsResponse

`usage`, `data.observationCount`, `data.unit` (`observation`), `data.risk_status`
(`unavailable`).

## AssetObservation (live-verified fields, 2026-12-08)

`observation_id`, `ip`, `port`, `transport`, `protocol`, `protocol_scheme`, `scheme`, `host`,
`title`, `url`, `observed_at`, `time`, `ip_country`, `ip_province`, `ip_city`, `organization`,
`geo_status`, `asn`, `ASN`, `status_code`, `body`, `raw_header`, `body_status`,
`certificate_status`, `body_truncated`, `certificates_truncated`, `hash_body_md5`, `body_md5s`,
`body_sha256s`, `resource_md5s`, `components`, `tech`, `domains`, `favicon_path`, `favicon_url`,
`favicon_md5`, `platform_labels[]`, `technology_evidence[]`, `body_contents[]`,
`tls_observations[]`, `banner`, `tcpdata`, `date`, `header`.

Two live observations where the published schema is looser than reality:

- `body_contents[]` items are
  `{body_md5, body_sha256, bytes, hash_basis, host, primary, url}` — not the
  `{id, sha256, md5, text, status, primary, truncated}` shape in the OpenAPI document.
- `technology_evidence[]` items are `{name}`; `platform_labels[]` items are
  `{id, name, source}`-ish and may be empty.

`tls_observations[]` carry `status`, `observed_at`, `server_name`, `source[]`, `tls_version`,
`cipher_suite`, `handshake_complete`, `chain_complete`, `verification` (`name`, `chain_valid`,
`hostname_valid`, `time_valid`, `revocation_checked`, `checked_at`), `error_code`, `certificates[]`
with `chain_index`, `parse_status`, validity window, subject/issuer names and SANs. Inspect
`hostname_valid`/`chain_valid` rather than assuming a certificate implies a trusted host.

Additional keys may appear (for example a numeric-keyed `"174": "20260812"` component marker).
Keep unknown keys rather than dropping them, and never reinterpret them without evidence.

## Pagination rules

- Offset pagination (`page`, `page_size`/`pageSize`) applies to search, batch, history, IP ports.
  Page only within `result_window`; `accessible_total` may be far below `total` (live example:
  `total` 7,588,528 vs `accessible_total` 10,000 vs `result_window` 10,000).
- Cursor pagination applies to `/ip/domain`, `/domain/record`. Omit `cursor` on the first call,
  return `nextCursor` unchanged while `hasMore` is true. An empty `list` is not an end marker;
  `total` stays `null`. Bound the page count and quota budget yourself.
- Results are live (`consistency: live`), not a frozen export. Concurrent calls change balances.

## Nulls and truncation

Preserve nulls, missing keys, and truncation markers (`body_truncated`, `certificates_truncated`).
`geo_status`, `whois_status`, `icp_status`, `risk_status` may be `unavailable`; that is unknown,
not "safe". `favicon_*` and `banner` may be empty strings on non-HTTP or non-TLS services.
