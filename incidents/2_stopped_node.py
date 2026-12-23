"""Stop a worker node, by default the one that holds the database."""

import argparse
import json
from datetime import UTC, datetime

from common import APP, REPLICAS, get, incident, kubectl, main, pods, ready, run

LABEL = '{{index .Config.Labels "io.x-k8s.kind.cluster"}}'


def choose_node(with_database):
    holds = pods("database")[0]["spec"]["nodeName"]
    workers = [
        node["metadata"]["name"]
        for node in get("nodes")["items"]
        if "node-role.kubernetes.io/control-plane" not in node["metadata"]["labels"]
    ]
    name = next(name for name in workers if (name == holds) == with_database)
    if run("docker", "inspect", "--format", LABEL, name).strip() != "release-guard":
        raise RuntimeError(f"{name} is not a node of the kind cluster release-guard")
    return name


def pods_per_node():
    nodes = [pod["spec"].get("nodeName") for pod in pods()]
    return ", ".join(f"{nodes.count(node)} on {node}" for node in sorted(set(nodes), key=str))


def spread_pods(watch):
    """Restart the app pod by pod, as `kubectl argo rollouts restart` does."""
    watch.say(f"App pods: {pods_per_node()}. Restarting them, so they spread again")
    now = f"{datetime.now(UTC):%Y-%m-%dT%H:%M:%SZ}"
    patch = json.dumps({"spec": {"restartAt": now}})
    kubectl("patch", "rollout", APP, "--type=merge", f"--patch={patch}")

    def restarted():
        fresh = [p for p in pods() if p["metadata"]["creationTimestamp"] >= now and ready(p)]
        return len(fresh) == len(pods()) == REPLICAS, f"{len(fresh)} new pods ready"

    watch.wait_for("new pods", 300, restarted)
    watch.say(f"App pods: {pods_per_node()}")


def play(with_database):
    node = choose_node(with_database)

    def start_node():
        run("docker", "start", node)

    with incident(put_back=start_node) as watch:
        here = [p["metadata"]["name"] for p in pods() if p["spec"]["nodeName"] == node]
        kind = "with" if with_database else "without"
        watch.broken(
            f"Stopping {node}, the worker {kind} the database. App pods on it: {len(here)}"
        )
        run("docker", "stop", node)

        def noticed():
            state = "Ready" if ready(get("node", node)) else "NotReady"
            return state == "NotReady", f"Kubernetes says the node is {state}"

        watch.wait_for("Kubernetes to notice", 180, noticed)

        def pods_elsewhere():
            return [p for p in pods() if p["spec"].get("nodeName") != node]

        def moved():
            database = pods("database")[0]
            text = "ready" if ready(database) else "not ready"
            if "deletionTimestamp" in database["metadata"]:
                text += ", waits for its node"
            count = len(pods_elsewhere())
            return count == REPLICAS, f"{count} app pods on the other worker, database {text}"

        def working():
            count = sum(ready(pod) for pod in pods_elsewhere())
            return count == REPLICAS, f"{count} of {REPLICAS} app pods ready"

        # Kubernetes waits five minutes for the node to come back.
        watch.wait_for("new app pods on the other worker", 420, moved)
        watch.wait_for("all app pods to be ready", 60, working, required=False)
        watch.say(f"Starting {node} again")

    # Kubernetes doesn't move running pods back, so all of them are on one worker now.
    spread_pods(watch)


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--without-database", action="store_true", help="stop the other worker")
arguments = parser.parse_args()
main(lambda: play(not arguments.without_database))
