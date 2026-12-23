# release-guard

A local Kubernetes setup that rolls back a bad release by itself. A new version of the app gets a small share of the traffic, Prometheus measures its errors and speed, and the release continues or goes back.

**Status:** in progress. Today the repo holds the app, its metrics, a way to make a version bad on purpose, and the pull request checks. The cluster part is planned.

| Part | Status |
|---|---|
| Order desk with `/metrics` and a fault setting | Works |
| Pull request checks | Works |
| Helm chart, database in the cluster, Argo CD | Planned |
| Prometheus rules, dashboard, test traffic, Argo Rollouts | Planned |
| Rollback test in GitHub Actions | Planned |
| Five planned failures with incident reports | Planned |

It is a local demo, not a production setup. It needs no cloud account.

## The app

An order desk for a small shop, copied from [platform-app](https://github.com/TashdidAlam/platform-app). It is one FastAPI container that stores orders, products and stock in DynamoDB Local. There is no login, so use test data only.

You need Docker.

```sh
docker compose up --build
```

Open http://localhost:8080, add the sample products on the Products page, then place an order.

## Metrics

http://localhost:8080/metrics has one histogram, `http_request_duration_seconds`, with the labels `method`, `route` and `status`. Its `_count` series is the number of requests.

- `route` is the template, such as `/orders/{order_id}`, so order IDs don't create new series. Requests that match no route, and the static files, are counted as `unmatched`.
- `/health` and `/metrics` are not counted. They are always fast and would hide problems.
- One bucket ends at exactly 0.5 seconds, because a release will be judged at 500 ms.

A new version will count as bad when more than 5% of its requests end in a 5xx error, or when its slowest 5% take longer than 500 ms. These are start values.

## Make a version bad

These settings break a share of the normal requests. They are off by default and never touch `/health` or `/metrics`, so the container still looks healthy. The app doesn't start with a value outside the range.

| Setting | Default | Meaning |
|---|---|---|
| `FAULT_ERROR_RATE` | `0` | Share of requests that answer with status 500, from 0 to 1 |
| `FAULT_SLOW_RATE` | `0` | Share of requests that wait first, from 0 to 1 |
| `FAULT_SLOW_SECONDS` | `1` | How long they wait, from 0 to 30 |

```sh
FAULT_ERROR_RATE=0.2 FAULT_SLOW_RATE=0.2 docker compose up --build
```

In PowerShell:

```powershell
$env:FAULT_ERROR_RATE = "0.2"; $env:FAULT_SLOW_RATE = "0.2"; docker compose up --build
```

A failed request stops before it reaches the database, so it changes no data.

## Tests and checks

You need [uv](https://docs.astral.sh/uv/).

```sh
uv run pytest
```

| Check | Tool | Blocks the merge on |
|---|---|---|
| Unit tests | pytest, Ruff | Any failed test or lint error |
| Secret scan | Gitleaks | Any secret in the Git history |

The merge rules are in [.github/rulesets/main.json](.github/rulesets/main.json). Actions are pinned to a commit SHA, and Dependabot proposes the updates.
