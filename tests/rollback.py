"""Release good and bad versions on the kind cluster and check what happens to them."""

import argparse
import json
import os
import subprocess
import sys
import time
from datetime import datetime
from urllib.parse import quote

CLUSTER = "kind-release-guard"
NAMESPACE = "order-desk"
WITHOUT_CHECKS = os.environ.get("WITHOUT_CHECKS") == "true"
FAULTS = {"errors": "faults.errorRate=0.2", "speed": "faults.slowRate=0.2"}

BAD_PHASES = ("Failed", "Error", "Inconclusive")

INSTALL_LIMIT = 5 * 60
RELEASE_LIMIT = 12 * 60
CLEANUP_LIMIT = 2 * 60

BUDGET_WINDOW = 10 * 60
ALLOWED_ERROR_SHARE = 0.01


def run(*command):
    done = subprocess.run(command, capture_output=True, text=True)  # noqa: S603
    if done.returncode:
        raise RuntimeError(f"{' '.join(command[:4])} ...: {done.stderr.strip()}")
    return done.stdout


def kubectl(*args):
    return run("kubectl", "--context", CLUSTER, *args)


def get(*args):
    return json.loads(kubectl("--namespace", NAMESPACE, "get", *args, "--output", "json"))


def ask_prometheus(query, at):
    path = "/api/v1/namespaces/monitoring/services/prometheus-operated:9090/proxy/api/v1/query"
    answer = json.loads(kubectl("get", "--raw", f"{path}?query={quote(query)}&time={at:.0f}"))
    result = answer["data"]["result"]
    return float(result[0]["value"][1]) if result else 0.0


def wait_for(goal, limit, check):
    print(f"Waiting for: {goal}", flush=True)
    start = time.monotonic()
    last = None
    while time.monotonic() - start < limit:
        try:
            done, state = check()
        except RuntimeError as error:
            done, state = False, str(error)
        if state != last:
            print(f"  {clock(time.monotonic() - start)}  {state}", flush=True)
            last = state
        if done:
            return
        time.sleep(2)
    fail(f"Gave up after {clock(limit)} waiting for: {goal}. Last state: {last}")


def fail(reason):
    summary(f"❌ {reason}")
    print(f"::error::{reason}", flush=True)
    sys.exit(1)


def summary(text):
    print(text, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as file:
            file.write(text + "\n\n")


def clock(seconds):
    return f"{int(seconds) // 60}:{int(seconds) % 60:02}"


def timestamp(text):
    return datetime.fromisoformat(text).timestamp()


def rollout_status():
    return get("rollout", "order-desk").get("status", {})


def install(*values):
    checks = "false" if WITHOUT_CHECKS else "true"
    command = ["helm", "upgrade", "--install", "order-desk", "chart"]
    command += ["--kube-context", CLUSTER, "--namespace", NAMESPACE, "--create-namespace"]
    for setting in [f"release.checks={checks}", *values]:
        command += ["--set", setting]
    run(*command)


def install_build(*values):
    tag = os.environ["IMAGE_TAG"]
    install("image.repository=release-guard", f"image.tag={tag}", *values)


def release(*values):
    """Release a version and return the status at its end, which is Healthy or Degraded."""
    stable = rollout_status()["stableRS"]
    install_build(*values)
    end = {}

    def finished():
        status = rollout_status()
        end.update(status)
        state = f"{status['phase']}, {status.get('updatedReplicas', 0)} new pods"
        if message := status.get("message"):
            state += f", {message}"
        new = status["currentPodHash"]
        promoted = status["phase"] == "Healthy" and status["stableRS"] == new
        return new != stable and (promoted or status["phase"] == "Degraded"), state

    wait_for("the end of the release", RELEASE_LIMIT, finished)
    return end


def wait_for_pods(version):
    """All pods run this version, are ready, and none of another version is left."""
    replicas = get("rollout", "order-desk")["spec"]["replicas"]

    def only_this_version():
        pods = get("pods", "--selector", "app=order-desk")["items"]
        ready = 0
        for pod in pods:
            conditions = {c["type"]: c["status"] for c in pod["status"].get("conditions", [])}
            right = pod["metadata"]["labels"]["rollouts-pod-template-hash"] == version
            ready += right and conditions.get("Ready") == "True"
        return ready == len(pods) == replicas, f"{ready} of {len(pods)} pods are right and ready"

    wait_for(f"{replicas} pods of version {version}", CLEANUP_LIMIT, only_this_version)


def analysis_of(version):
    runs = get("analysisruns", "--selector", f"rollouts-pod-template-hash={version}")["items"]
    return runs[0]["status"] if runs else {}


def show_checks(analysis):
    lines = ["| Check | Measured | Result |", "|---|---|---|"]
    for metric in analysis.get("metricResults", []):
        values = []
        for measurement in metric.get("measurements", []):
            # Without requests Prometheus has no answer, and the list is empty.
            answer = json.loads(measurement.get("value") or "[]")
            value = float(answer[0]) if answer else float("nan")
            text = {"traffic": f"{value:.0f}", "errors": f"{value:.1%}", "speed": f"{value:.2f} s"}
            values.append(text[metric["name"]])
        lines.append(f"| {metric['name']} | {', '.join(values)} | {metric['phase']} |")
    summary("\n".join(lines))


def requests_since(start, end, status=".*"):
    """Count from the last value of every pod. increase() would miss the start of a new pod."""
    series = f'http_request_duration_seconds_count{{namespace="{NAMESPACE}", status=~"{status}"}}'
    seconds = round(end - start)
    return ask_prometheus(
        f"(sum(max_over_time({series}[{seconds}s])) or vector(0))"
        f" - (sum({series} offset {seconds}s) or vector(0))",
        end,
    )


def show_budget(start):
    end = start + BUDGET_WINDOW
    minutes = BUDGET_WINDOW // 60
    wait_for(
        f"the end of the {minutes} minutes that are measured",
        BUDGET_WINDOW,
        lambda: (time.time() > end + 10, "measuring"),
    )
    requests = requests_since(start, end)
    failed = requests_since(start, end, "5..")
    if not requests:
        fail("Prometheus counted no requests")
    share = failed / requests
    summary(
        f"| First {minutes} minutes of the release, both versions together | |\n"
        "|---|---|\n"
        f"| Requests | {requests:,.0f} |\n"
        f"| Failed requests | {failed:,.0f} ({share:.2%}) |\n"
        f"| Error budget used, if {ALLOWED_ERROR_SHARE:.0%} may fail"
        f" | {share / ALLOWED_ERROR_SHARE:.0%} |"
    )


def start():
    summary("### Published version")
    install()

    def ready():
        status = rollout_status()
        phase = status.get("phase")
        return phase == "Healthy", f"{phase}, {status.get('message', '')}"

    wait_for("the first version", INSTALL_LIMIT, ready)
    kubectl("apply", "--kustomize", "traffic")

    def busy():
        rate = ask_prometheus(
            f'sum(rate(http_request_duration_seconds_count{{namespace="{NAMESPACE}"}}[30s]))',
            time.time(),
        )
        return rate > 40, f"{rate:.0f} requests per second"

    wait_for("the test traffic", INSTALL_LIMIT, busy)
    summary("✅ The image from `chart/values.yaml` runs and gets requests.")


def good():
    summary("### Good version, built from this commit")
    begin = time.time()
    end = release()
    if not WITHOUT_CHECKS:
        show_checks(analysis_of(end["currentPodHash"]))
    if end["phase"] != "Healthy":
        fail(f"The good version was not released: {end.get('message')}")
    took = clock(time.time() - begin)
    wait_for_pods(end["currentPodHash"])
    path = f"/api/v1/namespaces/{NAMESPACE}/services/order-desk:http/proxy/version"
    commit = json.loads(kubectl("get", "--raw", path))["commit"]
    if commit != os.environ["IMAGE_TAG"]:
        fail(f"The app says it is version {commit}")
    summary(f"✅ On all pods after {took}.")


def bad(check):
    summary(f"### Version that fails the check `{check}`")
    before = rollout_status()
    if before["phase"] != "Healthy":
        print("Going back to the good version, like a fix in Git would", flush=True)
        install_build()
        wait_for(
            "the good version",
            CLEANUP_LIMIT,
            lambda: ((s := rollout_status())["phase"] == "Healthy", s["phase"]),
        )
        before = rollout_status()
    begin = time.time()
    end = release(FAULTS[check])
    took = clock(time.time() - begin)
    if end["phase"] == "Healthy":
        if check == "errors":
            show_budget(begin)
        fail(f"The bad version was not stopped and reached all pods after {took}")

    analysis = analysis_of(end["currentPodHash"])
    show_checks(analysis)
    failed = [m["name"] for m in analysis.get("metricResults", []) if m["phase"] in BAD_PHASES]
    if not end.get("abort") or analysis.get("phase") != "Failed" or failed != [check]:
        fail(f"The release stopped, but not because of `{check}`: {end.get('message')}")
    if end["stableRS"] != before["stableRS"]:
        fail("The release stopped, but the good version is not the stable one any more")
    wait_for_pods(before["stableRS"])
    took = clock(timestamp(end["abortedAt"]) - timestamp(analysis["startedAt"]))
    if check == "errors":
        show_budget(begin)
        now = time.time()
        if late := requests_since(now - 60, now, "5.."):
            fail(f"{late:.0f} requests failed in the last minute, long after the rollback")
    summary(f"✅ Rolled back {took} after the first pod was ready. All pods run the good version.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("step", choices=["start", "good", "errors", "speed"])
    step = parser.parse_args().step
    if step in FAULTS:
        bad(step)
    else:
        {"start": start, "good": good}[step]()
