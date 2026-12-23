"""Block the network between the app and the database, then restart the database."""

import time

from common import REPLICAS, incident, kubectl, main, ready_pods, set_argo_cd_sync

STILL_FINE = 30
ALERT_LIMIT = 3 * 60


def play():
    with incident(put_back=lambda: set_argo_cd_sync(True)) as watch:

        def failed_requests():
            samples = watch.since_start()
            return samples[-1][2] - samples[0][2]

        # Argo CD would bring the rule back within seconds.
        set_argo_cd_sync(False)
        watch.broken("Removing the rule that lets the app reach the database")
        kubectl(
            "patch", "networkpolicy", "database", "--type=merge", '--patch={"spec":{"ingress":[]}}'
        )
        watch.wait_for(
            f"{STILL_FINE} seconds of traffic",
            STILL_FINE + 10,
            lambda: (
                time.time() > watch.start + STILL_FINE,
                f"{failed_requests()} failed requests",
            ),
        )

        watch.say("Restarting the database pod, so every connection has to be opened again")
        kubectl("delete", "pod", "database-0", "--wait=false")

        def database_is_back():
            pods = ready_pods("database")
            return bool(pods), f"database {'ready' if pods else 'not ready'}"

        def requests_fail():
            return failed_requests() > 0, f"{failed_requests()} failed requests"

        watch.wait_for("the first failed request", 60, requests_fail)
        watch.wait_for("the database pod", 120, database_is_back)
        watch.wait_for_alert(ALERT_LIMIT)
        watch.say(f"{len(ready_pods())} of {REPLICAS} app pods are ready")
        watch.say("Turning Argo CD on again, so it brings the rule back")


main(play)
