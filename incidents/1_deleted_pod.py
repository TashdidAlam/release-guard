"""Delete a running app pod."""

from common import REPLICAS, incident, kubectl, main, pods, ready_pods


def play():
    with incident(put_back=lambda: None) as watch:
        victim = ready_pods()[0]["metadata"]["name"]
        watch.broken(f"Deleting pod {victim}")
        kubectl("delete", "pod", victim, "--wait=false")

        def replaced():
            names = [pod["metadata"]["name"] for pod in pods()]
            count = len(ready_pods())
            state = f"{count} pods ready, old pod {'still there' if victim in names else 'gone'}"
            return count == REPLICAS and victim not in names, state

        watch.wait_for("a new pod", 120, replaced)


main(play)
