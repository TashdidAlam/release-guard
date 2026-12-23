"""Release the app with a memory limit that is too low."""

from common import get, incident, main, set_helm_values

LIMIT = "64Mi"
ALERT_LIMIT = 5 * 60


def play():
    with incident(put_back=set_helm_values) as watch:
        watch.broken(f"Releasing a memory limit of {LIMIT}")
        # Kubernetes refuses a limit below the request, so both change.
        set_helm_values(**{"resources.limits.memory": LIMIT, "resources.requests.memory": LIMIT})

        def killed():
            for pod in get("pods")["items"]:
                for container in pod["status"].get("containerStatuses", []):
                    for state in (container["state"], container["lastState"]):
                        if state.get("terminated", {}).get("reason") == "OOMKilled":
                            name = pod["metadata"]["name"]
                            return True, f"{name}: OOMKilled, {container['restartCount']} restarts"
            return False, "no pod killed yet"

        watch.wait_for("a pod that is killed", 180, killed)
        watch.wait_for_alert(ALERT_LIMIT)
        watch.say("Going back to the memory limit in Git")


main(play)
