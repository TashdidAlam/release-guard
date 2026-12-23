# 1. A deleted app pod

**Result:** users noticed nothing. Kubernetes replaced the pod in 6 to 13 seconds.

## What we broke

We deleted one of the five running app pods with `kubectl delete pod`, while k6 sent 50 requests per second.

## What users noticed

Nothing. In three runs, none of the 3,081 requests failed.

## How we saw it

Only in the list of pods. No alert fired, and none should: the app never had fewer than four ready pods.

| Time | |
|---|---|
| 0:00 | Pod deleted. It gets no new requests, but finishes the ones it has |
| 0:06 | The new pod is ready, five of five again. In the slowest run it took until 0:13 |

## How it was fixed

Kubernetes did it alone. The `Rollout` asks for five pods and starts a new one as soon as one is leaving. The old pod waits 5 seconds before it stops (`preStop` in [app.yaml](../chart/templates/app.yaml)), so the Service has time to stop sending requests to it.

## What we changed afterwards

Nothing. This is a clean stop, though. A pod that dies without a warning can't finish its requests: see [the stopped node](2_stopped_node.md).

Repeat it with `uv run incidents/1_deleted_pod.py`. Argo CD keeps running, because a deleted pod is not a change to anything in Git.
