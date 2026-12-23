# 5. A memory limit that is too low

**Result:** the checks of the release rolled it back without a person. Fewer than 40 requests failed.

## What we broke

We released a memory limit of 64 MiB instead of 192 MiB. The app uses 66 to 79 MiB under this traffic. The script sets the limit through Argo CD, as in [failure 3](3_missing_image.md).

## What users noticed

Very little:

| | First run | Second run |
|---|---|---|
| Failed requests | 38 of 14,227 (0.27%) | 36 of 12,757 (0.28%) |
| Time from the first failure to the last | 53 seconds | 72 seconds |

Only the one new pod was affected. The four old ones kept serving.

## How we saw it

We expected a pod that restarts until a person steps in. The checks of the release were faster. The second run:

| Time | |
|---|---|
| 0:00 | New limit released |
| 0:37 | The new pod is killed for the first time (`OOMKilled`) |
| 1:49 | Last failed request |
| 2:21 | The check for traffic fails for the third time, and the release goes back |
| 3:26 | The alert `RolloutDegraded` fires |

The new pod started, got its first requests, ran out of memory and was killed, again and again. For a few seconds in between it was ready, and that was enough for the release to go on to its checks.

**The check for traffic found it, not the one for errors.** A killed pod can't report its failed requests, so Prometheus saw no errors, only a version without requests. "No traffic means no release" was meant for a broken test setup. Here it was the only check that worked.

## How it was fixed

Argo Rollouts went back to the old version. After the alert, the script set the old limit again, as a person would in Git, and 33 seconds later nothing was *Degraded* any more.

## What we changed afterwards

The checks stay as they are. But they only start when a new pod has been ready once, and with a lower limit it never is. Argo Rollouts then waits 10 minutes by default and doesn't go back. Now it goes back after three minutes: `progressDeadlineSeconds` and `progressDeadlineAbort` in [app.yaml](../chart/templates/app.yaml). We tried it with 52 MiB: the pod was never ready, the old version was back on all five pods after three and a half minutes, and no request failed.

Repeat it with `uv run incidents/5_low_memory_limit.py`. Argo CD keeps running, because it does the release.
