# 4. A blocked database

**Result:** a wrong network rule did almost nothing until the database restarted. Then the whole shop went down, and no alert fired. Now an alert fires after a minute, and the shop keeps running without the database.

## What we broke

We removed the network rule that lets the app reach the database, as a wrong change in the chart could. 30 seconds later we restarted the database pod, as an update would.

Argo CD brings such a rule back within seconds after a change by hand. So the script turns its automatic sync off for this test.

## What users noticed

| | Before our changes | After |
|---|---|---|
| Requests that failed or could not be sent | 15,272 of 18,349 | 2,446 of 5,625 |
| What failed once the database had restarted | Every page | The pages with data. The start page worked |
| App pods ready | 0 of 5, restarting in a loop | 5 of 5 |
| Alert | None in 5 minutes | `RequestsFailing`, 62 seconds after the restart |
| Last failed request | 5:50 | 1:37 |

The script repairs the rule when an alert fires, or after five minutes without one. So the shorter outage comes from the alert.

## How we saw it

The first run, before our changes:

| Time | |
|---|---|
| 0:00 | Rule removed. No request fails |
| 0:30 | Database pod restarted. The app has to connect again and can't |
| 0:31 | First failed request |
| 0:37 | The database is ready again, but nobody can reach it |
| 5:37 | Still no alert. The script gives up and repairs the rule |

**The rule was wrong long before anybody could notice.** On this cluster a network rule only stops new connections, and the app keeps its old ones open. In an extra test without the database restart, no request failed in three minutes. In two later runs 10 and 14 requests failed in the first 30 seconds, probably because the app sometimes needs one more connection.

**The pods did not look healthy.** We expected that, because `/health` doesn't ask the database. But every request waited up to 60 seconds for a connection, up to four times. Soon all threads of the app were waiting, and none was left to answer `/health`, `/metrics` or the start page.

**This also hid the problem.** A request that never ends is not counted as an error, and an app that doesn't answer reports no numbers. The dashboard was empty instead of red.

## How it was fixed

The script turned Argo CD on again, and Argo CD put the rule from Git back. The shop worked again 4 to 13 seconds later.

## What we changed afterwards

- **Two alerts** in [monitoring.yaml](../chart/templates/monitoring.yaml). `RequestsFailing` fires when more than 5% of all requests end in an error. `PodsNotAnswering` fires when Prometheus reaches fewer than four of the five pods, so it also sees an app that hangs. We tested it with the old app: it fired 64 seconds after the database restart, while no pod was ready.
- **Short time limits** for the database in [store.py](../app/store.py): one second to connect, two to answer, two attempts. A request now fails quickly, the app can still answer, and the errors are counted.

The numbers above come from an image built on the laptop. We repeated the test with the published image that [values.yaml](../chart/values.yaml) names now: the alert fired 57 seconds after the database restart, and all five pods stayed ready.

Repeat it with `uv run incidents/4_blocked_database.py`.
