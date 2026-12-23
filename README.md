# release-guard

A local Kubernetes setup that rolls back a bad release by itself. A new version of the app gets a small share of the traffic, Prometheus measures its errors and speed, and the release continues or goes back.

**Status:** in progress. Today a change in Git reaches a local cluster by itself. Judging a new version and rolling it back is planned.

| Part | Status |
|---|---|
| Order desk with `/metrics` and a fault setting | Works |
| Pull request checks | Works |
| Helm chart, database in the cluster, Argo CD | Works |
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

## Run it in Kubernetes

You need Docker, [kind](https://kind.sigs.k8s.io/), kubectl and Helm. Docker needs about 6 GB of memory for all planned parts.

```sh
kind create cluster --config cluster/kind.yaml
helm install argocd argo-cd --repo https://argoproj.github.io/argo-helm --version 10.20.13 --namespace argocd --create-namespace --values cluster/argocd-values.yaml --wait
kubectl apply -f cluster/argocd-app.yaml
```

Argo CD reads the chart from `main` and installs five copies of the app and the database. Open the app at http://localhost:8080:

```sh
kubectl -n order-desk port-forward service/order-desk 8080:80
```

Open Argo CD at https://localhost:8443. The browser warns about its self-signed certificate. The user is `admin`, and the second command shows the password:

```sh
kubectl -n argocd port-forward service/argocd-server 8443:443
kubectl -n argocd get secret argocd-initial-admin-secret -o go-template='{{.data.password | base64decode}}'
```

`kind delete cluster --name release-guard` removes everything.

### How a new version gets there

1. A change to the app is merged. The [Image workflow](.github/workflows/image.yml) builds the image and tags it with the commit SHA.
2. A second pull request puts that SHA into `image.tag` in [chart/values.yaml](chart/values.yaml).
3. Argo CD checks Git every two to three minutes and updates the cluster. It also undoes changes that somebody makes in the cluster by hand.

### What the chart sets up

- The app runs as a normal user with a read-only file system, and its copies are spread over the worker nodes.
- The database keeps its data on a volume, so orders survive a restart of its pod.
- Only the app and the job that creates the tables can reach the database. The app can't reach anything else, except DNS.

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

In the cluster they are `faults` in [chart/values.yaml](chart/values.yaml). With Docker Compose:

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
| Chart | Helm, kubeconform | A chart that doesn't render or doesn't match the Kubernetes 1.37 schemas |

The merge rules are in [.github/rulesets/main.json](.github/rulesets/main.json). Actions are pinned to a commit SHA, and Dependabot proposes the updates.
