"""Release an image tag that doesn't exist."""

from common import get, incident, main, set_helm_values

TAG = "does-not-exist"
ALERT_LIMIT = 5 * 60


def play():
    with incident(put_back=set_helm_values) as watch:
        watch.broken(f"Releasing image tag {TAG}")
        set_helm_values(**{"image.tag": TAG})

        def cannot_start():
            for pod in get("pods")["items"]:
                for container in pod["status"].get("containerStatuses", []):
                    reason = container["state"].get("waiting", {}).get("reason", "")
                    if TAG in container["image"] and "Image" in reason:
                        return True, f"{pod['metadata']['name']}: {reason}"
            return False, "no pod with the new tag yet"

        watch.wait_for("a pod that can't start", 180, cannot_start)
        watch.wait_for_alert(ALERT_LIMIT)
        watch.say("Going back to the image tag in Git")


main(play)
