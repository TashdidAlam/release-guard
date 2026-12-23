# 2. A stopped node

**Result:** it depends on the node. Without the database, the shop recovered by itself. With it, most requests failed until the node was back.

## What we broke

We stopped one of the two worker nodes with `docker stop`, like a server that is switched off. We did it with both, because the volume of the database belongs to one worker:

- **`release-guard-worker`** ran the database and two of the five app pods.
- **`release-guard-worker2`** ran two app pods and no database.

## What users noticed

| | Worker without the database | Worker with the database |
|---|---|---|
| Failed requests | 1,388 of 19,323 (7%) | 14,760 of 20,267 (73%) |
| Last failed request | 2:43, while the node was still off | 6:28, after the node was back |
| First alert | `PodsNotAnswering` after 0:59 | `PodsNotAnswering` and `RequestsFailing` after 1:09 |

Without the database, almost all failures came in the first minute, before Kubernetes noticed the stopped node. In a second run with the same worker, three app pods were on it. Then 1,703 of 19,106 requests failed (9%): 1,544 in the first minute, 144 in the second, 15 in the third and none later.

The app itself reported no error in that run. The failed requests went to pods that were gone, so only k6 could see them.

## How we saw it

Both nodes went through the same steps:

| Time | |
|---|---|
| 0:00 | Node stopped. Its app pods are gone, but still get requests |
| 0:49 | Kubernetes calls the node *NotReady* and starts to take its pods out of the Service |
| 1:00 | Alert |
| 5:50 | Kubernetes gives up on the pods and starts new ones on the other worker |
| 6:03 | Five of five app pods are ready, and the script starts the node again |

We expected all pods to move to the other worker. The app pods did, but only after five minutes. **The database never moved.** Its volume is a folder on the stopped node. Kubernetes also can't know if the old pod is really dead, so it doesn't start a second one that could write to the same data.

These are the runs with the changes below. Before them, the shop did much worse without its database:

- About 2,970 of 3,000 requests per minute failed or could not be sent, the start page included. Every request waited for the database until the app couldn't answer at all, as in [failure 4](4_blocked_database.md).
- Kubernetes restarted the hanging app pods again and again. After the node was back, all five were ready only two minutes later.
- No alert fired in the eight minutes of the test.

## How it was fixed

We started the node again. The database was ready about 25 seconds later, and the products were still there.

One thing stayed wrong without any message: all five app pods were on one worker now, because Kubernetes doesn't move running pods. The next stopped node could have taken all of them. The script restarts the pods one by one, and they spread over both workers again.

## What we changed afterwards

- **The alert `PodsNotAnswering`** in [monitoring.yaml](../chart/templates/monitoring.yaml). The usual Kubernetes alerts for a missing node wait 15 minutes.
- **Short time limits for the database**, from [failure 4](4_blocked_database.md). Now the pages without data keep working, and all app pods stay ready.
- **`RolloutDegraded` ignores missing pods.** In the second run it fired too and sent us to Git, although nothing had been released.
- **Prometheus and k6 run on the control plane node.** Before, Prometheus could be on the stopped worker, and nobody would have measured anything.

**What we did not change:** the database is still one copy on one node. A real setup needs a database with several copies, or a volume that can move, such as a network disk.

Repeat it with `uv run incidents/2_stopped_node.py`, and add `--without-database` for the other worker. Argo CD keeps running, because a stopped node is not a change to anything in Git.
