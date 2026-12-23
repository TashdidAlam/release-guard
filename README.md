# release-guard

A local Kubernetes setup that rolls back a bad release by itself. A new version of the app gets a small share of the traffic, Prometheus measures its errors and speed, and the release continues or goes back.

![Dashboard while a version with 20% errors is released: its error line jumps over the limit, then the old version gets all requests back](docs/rollback.gif)

*A version with 20% errors is released and taken back, sped up. Nobody touches it. The numbers at the top cover the last 4 minutes.*

| First 10 minutes of a release with 20% errors | With the checks | Without them |
|---|---|---|
| Failed requests | 0.65% | 12.59% |
| Version with errors | Rolled back after 1:45 | On all pods after 6:23 |

The numbers come from [the rollback test](#the-rollback-test), which runs in GitHub Actions on a fresh cluster. There are also [five planned failures](#planned-failures) with a script and an incident report each.

It is a local demo, not a production setup. It needs no cloud account.

```mermaid
flowchart LR
  G["Git<br/>wanted version"] --> CD["Argo CD"] --> RO["Argo Rollouts<br/>releases in steps"]
  RO --> OLD["Old version<br/>4 pods"]
  RO --> NEW["New version<br/>1 pod"]
  K6["k6<br/>test traffic"] --> OLD
  K6 --> NEW
  OLD --> P["Prometheus"]
  NEW --> P
  P -->|"good or bad?"| RO
  P --> GR["Grafana"]
```

A version with icons, one release step by step and the rollback test are in [docs/architecture-icons.drawio](docs/architecture-icons.drawio). Open the file in [draw.io](https://app.diagrams.net).

## The app

An order desk for a small shop, copied from [platform-app](https://github.com/TashdidAlam/platform-app). It is one FastAPI container that stores orders, products and stock in DynamoDB Local. There is no login, so use test data only.

You need Docker.

```sh
docker compose up --build
```

Open http://localhost:8080, add the sample products on the Products page, then place an order.

## Run it in Kubernetes

You need Docker, [kind](https://kind.sigs.k8s.io/), kubectl and Helm. Docker needs about 6 GB of memory.

```sh
kind create cluster --config cluster/kind.yaml
helm install prometheus kube-prometheus-stack --repo https://prometheus-community.github.io/helm-charts --version 96.9.4 --namespace monitoring --create-namespace --values cluster/prometheus-values.yaml --wait
helm install argo-rollouts argo-rollouts --repo https://argoproj.github.io/argo-helm --version 2.44.2 --namespace argo-rollouts --create-namespace --values cluster/rollouts-values.yaml --wait
helm install argocd argo-cd --repo https://argoproj.github.io/argo-helm --version 10.20.13 --namespace argocd --create-namespace --values cluster/argocd-values.yaml --wait
kubectl apply -f cluster/argocd-app.yaml
kubectl apply -k traffic
```

Argo CD reads the chart from `main` and installs five copies of the app and the database. The last command starts [k6](https://k6.io/), which sends 50 requests per second to the app. Open the app at http://localhost:8080:

```sh
kubectl -n order-desk port-forward service/order-desk 8080:80
```

Open the dashboard at http://localhost:3000/d/release-guard. Looking needs no login:

```sh
kubectl -n monitoring port-forward service/prometheus-grafana 3000:80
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

## How a release is judged

```mermaid
flowchart LR
  A["New version<br/>in Git"] --> B["1 of 5 pods"] --> C{"Requests, errors<br/>and speed fine?"}
  C -->|"yes"| D["2, 3, then<br/>all 5 pods"]
  C -->|"no"| E["Back to the<br/>old version"] --> F["Alert, and a person<br/>fixes it in Git"]
```

[Argo Rollouts](https://argoproj.github.io/rollouts/) replaces the pods in steps of 20%, 40% and 60%, with two minutes after each step, and then all of them. There is no gateway, so the share of the traffic follows the number of pods.

From the first step on, Prometheus is asked about the new version every 30 seconds:

| Check | Bad when |
|---|---|
| Errors | More than 5% of its requests end in a 5xx error |
| Speed | Its slowest 5% take longer than 500 ms |
| Traffic | It got fewer than 100 requests in 30 seconds |

- **Only the new version counts.** Every measurement carries the version of its pod. An average of both versions would hide a problem in one of five pods.
- **One bad result can be chance.** A check may fail twice during a release. The third time stops it.
- **No traffic means no release.** Nobody can say if an unused version is good, so the old one comes back.
- **A version that never starts is stopped too.** The checks need a running pod, so a time limit of three minutes covers this case.

After a rollback Git still names the bad version, and Argo CD and Argo Rollouts show *Degraded*. That is intended: users have the old version, and a person fixes or reverts the change in Git. The alert `RolloutDegraded` fires in Prometheus. It is not connected to mail or chat.

The limits are `release` in [chart/values.yaml](chart/values.yaml), and the checks are in [chart/templates/checks.yaml](chart/templates/checks.yaml).

### The rollback test

The [Rollback test workflow](https://github.com/TashdidAlam/release-guard/actions/workflows/rollback-test.yml) starts on every pull request. A small job first looks at the changed files, and the test only runs if the app, the chart, the traffic, the cluster or the test itself changed. It takes about 20 minutes and prints its measurements on the page of the run.

1. It creates a kind cluster with Prometheus and Argo Rollouts, installs the published image from [chart/values.yaml](chart/values.yaml) and starts the k6 traffic. Argo CD is not part of the test.
2. It builds the app of the pull request and releases it as a good version. It has to reach all pods.
3. It releases the same app with 20% errors, and then with 20% slow requests. Both have to be rolled back by the check for errors or speed. A timeout or a pod that doesn't start doesn't count.

**Does the test notice a missing rollback?** Start the workflow with **Run workflow** and tick the option that removes the checks. Nothing stops the version with errors then, and the run has to be red.

These numbers come from one run of each kind, on 23 December 2026. They cover the first 10 minutes of the release with errors, at 50 requests per second, and count both versions together:

| | With the checks | Without them |
|---|---|---|
| Version with errors | Rolled back 1:45 after its first pod was ready | On all pods after 6:23 |
| Failed requests | 195 of 29,898 (0.65%) | 3,757 of 29,832 (12.59%) |
| Error budget used, if 1% may fail | 65% | 1259% |

With the checks the damage ends at about 200 failed requests. Without them every fifth request keeps failing until a person steps in. The share of the budget depends on the time range, so it only means something together with the 10 minutes.

The steps are in [tests/rollback.py](tests/rollback.py). The script only talks to the kind cluster `release-guard`.

### What the chart sets up

- The app runs as a normal user with a read-only file system, and its copies are spread over the worker nodes.
- The database keeps its data on a volume, so orders survive a restart of its pod.
- Only the app and the job that creates the tables can reach the database. The app can't reach anything else, except DNS.

## Planned failures

Each script breaks one thing on the local cluster, waits until it is noticed, and puts everything back. The reports say what users noticed, how we saw it and what we changed afterwards.

| Report | What users noticed | Who fixed it |
|---|---|---|
| [1. A deleted app pod](incidents/1_deleted_pod.md) | Nothing | Kubernetes |
| [2. A stopped node](incidents/2_stopped_node.md) | Most requests failed until the node was back. Without the database on it, the shop recovered by itself | A person, or Kubernetes |
| [3. An image tag that doesn't exist](incidents/3_missing_image.md) | Nothing, but no other release got through | A person, in Git |
| [4. A blocked database](incidents/4_blocked_database.md) | The whole shop was down. After our changes, only the pages with data | A person |
| [5. A memory limit that is too low](incidents/5_low_memory_limit.md) | Fewer than 40 failed requests | The checks of the release |

The scripts need [uv](https://docs.astral.sh/uv/) and the cluster from above, with Argo CD and the k6 traffic. Run one at a time:

```sh
uv run incidents/1_deleted_pod.py
```

- **They only talk to the kind cluster `release-guard`.** Every command names it, whatever your kubectl settings say.
- **k6 counts the failed requests.** The app can't count a request that never reaches it.
- **Prometheus and k6 run on the control plane node,** so they keep measuring while a worker is stopped.

## Metrics

http://localhost:8080/metrics has one histogram, `http_request_duration_seconds`, with the labels `method`, `route` and `status`. Its `_count` series is the number of requests.

- `route` is the template, such as `/orders/{order_id}`, so order IDs don't create new series. Requests that match no route, and the static files, are counted as `unmatched`.
- `/health` and `/metrics` are not counted. They are always fast and would hide problems.
- One bucket ends at exactly 0.5 seconds, because a release is judged at 500 ms.
- In the cluster Prometheus adds `version`, the hash that Argo Rollouts gives to the pods of a version.

## Make a version bad

These settings break a share of the normal requests. They are off by default and never touch `/health` or `/metrics`, so the container still looks healthy. The app doesn't start with a value outside the range.

| Setting | Default | Meaning |
|---|---|---|
| `FAULT_ERROR_RATE` | `0` | Share of requests that answer with status 500, from 0 to 1 |
| `FAULT_SLOW_RATE` | `0` | Share of requests that wait first, from 0 to 1 |
| `FAULT_SLOW_SECONDS` | `1` | How long they wait, from 0 to 30 |

In the cluster they are `faults` in [chart/values.yaml](chart/values.yaml), and a change in Git releases a bad version. With Docker Compose:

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
| Chart | Helm, kubeconform | A chart that doesn't render or doesn't match the schemas of Kubernetes 1.37, Argo Rollouts and Prometheus |
| Rollback test | kind, k6, Argo Rollouts | A good version that doesn't reach all pods, or a bad one that isn't rolled back |

The merge rules are in [.github/rulesets/main.json](.github/rulesets/main.json). Actions are pinned to a commit SHA, and Dependabot proposes the updates.
