"""Shared parts of the incident scripts: talk to the cluster, watch the traffic, wait."""

import json
import subprocess
import sys
import threading
import time
from contextlib import contextmanager
from datetime import datetime

CLUSTER = "kind-release-guard"
APP = "order-desk"
REPLICAS = 5
QUIET = 15


def run(*command):
    try:
        done = subprocess.run(command, capture_output=True, text=True, timeout=60)  # noqa: S603
    except subprocess.TimeoutExpired as error:
        raise RuntimeError(f"{' '.join(command[:6])} ...: no answer") from error
    if done.returncode:
        raise RuntimeError(f"{' '.join(command[:6])} ...: {done.stderr.strip()}")
    return done.stdout


def kubectl(*args, namespace=APP):
    return run("kubectl", "--context", CLUSTER, "--namespace", namespace, *args)


def get(*args, namespace=APP):
    return json.loads(kubectl("get", *args, "--output", "json", namespace=namespace))


def firing_alerts():
    path = "/api/v1/namespaces/monitoring/services/prometheus-operated:9090/proxy/api/v1/alerts"
    alerts = json.loads(kubectl("get", "--raw", path))["data"]["alerts"]
    return {alert["labels"]["alertname"] for alert in alerts if alert["state"] == "firing"}


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def ready(thing):
    conditions = thing["status"].get("conditions", [])
    return any(c["type"] == "Ready" and c["status"] == "True" for c in conditions)


def pods(app=APP):
    return get("pods", "--selector", f"app={app}")["items"]


def ready_pods(app=APP):
    return [pod for pod in pods(app) if ready(pod) and "deletionTimestamp" not in pod["metadata"]]


def change_argo_cd_app(spec):
    patch = json.dumps({"spec": spec})
    kubectl("patch", "application", APP, "--type=merge", f"--patch={patch}", namespace="argocd")


def set_helm_values(**values):
    """Release other chart values through Argo CD, as a change in Git would."""
    parameters = [{"name": name, "value": value} for name, value in values.items()]
    change_argo_cd_app({"source": {"helm": {"parameters": parameters} if parameters else None}})


def set_argo_cd_sync(enabled):
    change_argo_cd_app({"syncPolicy": {"automated": {"enabled": enabled}}})


class Incident:
    """Measures from outside the app, so requests that never reach a pod count too."""

    def __init__(self):
        self.samples = []
        self.alerts = {}
        self.known_alerts = set()
        self.start = self.quiet_from = time.time()
        self._stop = threading.Event()
        self._threads = [
            threading.Thread(target=self._repeat, args=(self._read_traffic, 1), daemon=True),
            threading.Thread(target=self._repeat, args=(self._read_alerts, 5), daemon=True),
        ]

    def _repeat(self, read, pause):
        while not self._stop.is_set():
            try:
                read()
            except RuntimeError:
                pass
            self._stop.wait(pause)

    def _read_traffic(self):
        path = f"/api/v1/namespaces/traffic/pods/{self._k6}:6565/proxy/v1/metrics"
        found = {}
        for metric in json.loads(kubectl("get", "--raw", path))["data"]:
            found[metric["id"]] = metric["attributes"]["sample"]
        if "http_req_failed" not in found:
            return
        requests = found["http_reqs"]["count"]
        failed = round(found["http_req_failed"]["rate"] * requests)
        unsent = found.get("dropped_iterations", {"count": 0})["count"]
        self.samples.append((time.time(), requests, failed, unsent))

    def _read_alerts(self):
        firing = firing_alerts()
        # An old alert counts again once it has stopped.
        self.known_alerts &= firing
        for name in firing - self.known_alerts - self.alerts.keys():
            self.alerts[name] = time.time()
            self.say(f"Alert {name} fires")

    def say(self, text):
        print(f"{clock(time.time() - self.start):>6}  {text}", flush=True)

    def wait_for(self, goal, limit, check, required=True):
        """Wait until check() returns (True, state). Print each new state."""
        self.say(f"Waiting for {goal}")
        begin = time.monotonic()
        last = None
        while time.monotonic() - begin < limit:
            try:
                done, state = check()
            except RuntimeError as error:
                done, state = False, str(error)
            if state != last:
                self.say(f"  {state}")
                last = state
            if done:
                return
            time.sleep(1)
        reason = f"Gave up after {clock(limit)} waiting for {goal}"
        if required:
            raise TimeoutError(f"{reason}. Last: {last}")
        self.say(reason)

    def _healthy(self):
        phase = get("rollout", APP).get("status", {}).get("phase")
        ready_count = len(ready_pods())
        missing = [node["metadata"]["name"] for node in get("nodes")["items"] if not ready(node)]
        if not ready_pods("database"):
            missing.append("database")
        if missing:
            return False, f"{ready_count} pods ready, not ready: {', '.join(missing)}"
        app = get("application", APP, namespace="argocd")["status"]
        sync, health = app["sync"]["status"], app["health"]["status"]
        # An old sync can still hang while the app already looks fine.
        busy = app.get("operationState", {}).get("phase") == "Running"
        state = f"{ready_count} pods ready, release {phase}, Argo CD {sync} {health}"
        state += ", still syncing" if busy else ""
        wanted = (REPLICAS, "Healthy", "Synced", "Healthy")
        return (ready_count, phase, sync, health) == wanted and not busy, state

    def _quiet(self):
        """No request failed or stayed unsent for a while, and there were requests."""
        now = time.time()
        recent = [sample for sample in self.samples if sample[0] > now - QUIET - 2]
        if now < self.quiet_from + QUIET or len(recent) < 2 or recent[-1][0] < now - 5:
            return False, "measuring the traffic"
        first, last = recent[0], recent[-1]
        rate = (last[1] - first[1]) / (last[0] - first[0])
        bad = last[2] - first[2] + last[3] - first[3]
        if bad:
            return False, "requests still fail"
        return rate > 40, f"{rate:.0f} requests per second, none failed"

    def begin(self):
        self.wait_for("a healthy app", 900, self._healthy)
        k6 = [pod for pod in get("pods", namespace="traffic")["items"] if ready(pod)]
        self._k6 = k6[0]["metadata"]["name"]
        self.known_alerts = firing_alerts()
        for thread in self._threads:
            thread.start()
        self.wait_for(f"{QUIET} seconds without a failed request", 180, self._quiet)
        self.say(f"Alerts that already fire: {', '.join(sorted(self.known_alerts))}")

    def wait_for_alert(self, limit):
        def fired():
            return bool(self.alerts), "an alert fires" if self.alerts else "no alert yet"

        self.wait_for("an alert", limit, fired, required=False)

    def since_start(self):
        """The last sample before the incident and all that follow."""
        first = max(i for i, sample in enumerate(self.samples) if sample[0] <= self.start)
        return self.samples[first:]

    def broken(self, text):
        self.start = time.time()
        self.say(text)

    def recovered(self, limit=600):
        self.wait_for("a healthy app", limit, self._healthy)
        self.quiet_from = time.time()
        self.wait_for(f"{QUIET} seconds without a failed request", 180, self._quiet)

    def end(self):
        self._stop.set()
        after = self.since_start()
        before = after[0]
        requests, failed, unsent = (after[-1][i] - before[i] for i in (1, 2, 3))
        print("\n| Measured by k6 | |\n|---|---|")
        print(f"| Requests | {requests + unsent:,} in {clock(after[-1][0] - self.start)} |")
        print(f"| Failed | {failed:,} |")
        print(f"| Not sent, because too many others were still waiting | {unsent:,} |")
        steps = list(zip(after, after[1:], strict=False))
        bad = [new[0] for old, new in steps if new[2] + new[3] > old[2] + old[3]]
        minutes = [0] * (int(after[-1][0] - self.start) // 60 + 1)
        for old, new in steps:
            minutes[int(new[0] - self.start) // 60] += new[2] + new[3] - old[2] - old[3]
        if bad:
            print(f"| Failed or not sent, per minute | {', '.join(map(str, minutes))} |")
            print(f"| First failure seen | {clock(bad[0] - self.start)} |")
            print(f"| Last failure seen | {clock(bad[-1] - self.start)} |")
        for name, at in sorted(self.alerts.items(), key=lambda item: item[1]):
            print(f"| Alert {name} | {clock(at - self.start)} |")
        print(f"\nStarted {datetime.fromtimestamp(self.start):%Y-%m-%d %H:%M:%S}")


@contextmanager
def incident(put_back):
    """Run the body as an incident. Put everything back and show the numbers, whatever happens."""
    watch = Incident()
    watch.begin()
    try:
        yield watch
    finally:
        put_back()
        watch.recovered()
        watch.end()


def main(play):
    try:
        play()
    except (RuntimeError, TimeoutError) as error:
        sys.exit(f"Stopped: {error}")
