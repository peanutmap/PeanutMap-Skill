# PeanutMap query DSL

`sql_text` / `sql_list[]` carry a PeanutMap expression: **not** SQL, **not** Elasticsearch JSON,
**not** ZoomEye `qbase64`. Send it as a plain string; never Base64-encode it.

## Syntax

```text
ip="203.0.113.10" && port="443"
ip="203.0.113.0/24"
domain="example.com"
country="US" && protocol="https"
title="nginx"
country="US" || country="CA"
(port="80" || port="443") && title="admin"
```

- Comparison uses `=` with the value in double quotes.
- `&&` is AND, `||` is OR, parentheses group. Combine at most as deeply as 12 levels.
- Matching depends on the field: `title` is a phrase search; keyword-ish fields match their
  indexed values. Do not assume substring, wildcard, regex, or range operators exist.

## Limits

| Limit | Value |
| --- | --- |
| One expression | 4096 UTF-8 bytes, 256 tokens, 12 nesting levels |
| `sql_list` (batch / rank) | 1-1000 complete expressions (plan batch limit may be lower) |
| Result window | `policy.max_results` (live: 10000); page only inside it |

`batch` trims each expression, deduplicates, then ORs the remainder. Billing counts the distinct
expressions, so merge near-identical expressions before sending. `rank` takes exactly one of
`sql_text` and `sql_list`.

## Documented fields

These field names appear in the official agent/developer guide. Treat the official page as the
source of truth and re-read it when a query matters:

| Field | Meaning | Example |
| --- | --- | --- |
| `ip` | observed IPv4/IPv6 address, CIDR allowed in DSL | `ip="203.0.113.0/24"` |
| `port` | observed service port | `port="8443"` |
| `domain` | observed domain | `domain="example.com"` |
| `country` | IP geo country code | `country="US"` |
| `protocol` | observed protocol/scheme label | `protocol="https"` |
| `title` | page title, phrase search | `title="nginx"` |

Do **not** extrapolate from response field names. An `AssetObservation` returning
`favicon_md5`, `components`, or `tls_observations` does not prove `favicon_md5="..."` is a valid
DSL condition. If a task needs another field, first fetch
<https://peanutmap.org/agent.md> and <https://peanutmap.org/api-guide.md>; if the field is still
undocumented, tell the user the query would be an unverified guess and get approval before
spending quota on a probe.

## Live-verified field outside the official guides

| Field | Meaning | Example | Verified |
| --- | --- | --- | --- |
| `body` | full-text match over captured response bodies | `body="dedecms" && port="80"` | 2026-12-08 |

`body` is absent from the agent and developer guides, but the live API accepts it and returns
matches. The trap is breadth, not syntax:

| Query | Result (2026-12-08) |
| --- | --- |
| `body="dedecms"` (bare) | `503 SERVICE_UNAVAILABLE`, msg `本地ES连接失败或超时`, twice |
| `body="dedecms" && country="CN"` | `code: 0`, `total` 153 |
| `body="dedecms" && port="80"` | `code: 0`, `total` 120 |
| `body="dedecms.com"` | `code: 0`, `total` 13 |

So a bare `body=` runs a broad full-text scan that the backend's local ES cannot finish; it fails
as a 503 rather than a 422 `QUERY_TOO_BROAD`. Those 503s were not billed (`used` unchanged), but do
not turn them into a retry loop. Always add a second condition, or use a distinctive phrase.
Prefer `title`/`components`/`tech` when the same evidence is available there.

`title="dedecms"` returns `total: 0` on a corpus whose bodies mention dedecms — `title` matches page
titles only, so an empty `title` result says nothing about body content.

## Query design rules

1. Narrow first. Target one IP, one domain, or a tight conjunction before any broad sweep.
2. Start at `page_size` 1 to validate syntax and hit rate; widen only after the shape is known.
3. Keep the time range as small as the question allows (`1m`, `6m`, `1y`, or a `custom` window).
   `custom` needs both `from` and `to` as RFC3339 with a timezone and means `[from,to)`.
4. Expect a 422 or plan rejection for broad expressions such as a bare `port="443"` sweep. Do not
   respond by splitting it into a hundred variants; that multiplies quota instead of narrowing.
   A bare `body=` is worse: it fails as 503, so treat 503 on a body query as "too broad or backend
   scan failure", not as an outage to retry blindly.
5. Empty results are still billed and do **not** prove the asset is absent — only that this
   observation set did not match inside the chosen window.

## Time windows

| `time_range` | Meaning |
| --- | --- |
| omitted | administrator-configured default |
| `1m` / `6m` / `1y` | trailing window |
| `custom` | explicit `from`/`to`, `[from,to)`, bounded by `policy.max_custom_days` |

Only `/search/*`, `/ip/info`, `/ip/port`, `/ip/statistics` accept time parameters. `/ip/domain`,
`/domain/record`, and `/domain/statistics` do not — passing them is a 400.

## CIDR

The IP endpoints take one literal address and reject CIDR. For a range, use the DSL on a search
endpoint:

```bash
scripts/peanutmap.py search 'ip="203.0.113.0/24" && port="443"' --page-size 10
```

## From a question to an expression

| User question | Expression | Endpoint |
| --- | --- | --- |
| What is exposed on this IP? | n/a (single IP) | `ip-ports`, `ip-info` |
| Is 443 open on this IP? | n/a (single IP + port) | `history` with `ip`, `port` |
| What does this host serve? | `domain="x"` or `ip="x"` | `search` |
| Which hosts run nginx in DE? | `country="DE" && title="nginx"` | `search` |
| Which domains resolve to this IP? | n/a | `ip-domains` |
| How has this domain's DNS changed? | n/a | `domain-records` |
| How many observations for this IP? | n/a | `ip-stats` |
| What do results look like by country/port? | same filters | `rank` |

`rank` answers "distribution of X", not "list of X". Use `search` when the user needs individual
observations, `rank` when they need counts and proportions.
