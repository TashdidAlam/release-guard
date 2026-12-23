# 3. An image tag that doesn't exist

**Result:** users noticed nothing. But the release hung without a message, and going back in Git didn't free it. Now an alert fires after a minute and a half, and a fix gets through.

## What we broke

We released the image tag `does-not-exist`, like a typing error in [values.yaml](../chart/values.yaml).

`main` only accepts pull requests, so the script doesn't change Git. It gives Argo CD a parameter that replaces the tag, and Argo CD releases it the same way.

## What users noticed

Nothing. The old version kept running on all five pods. In three runs, none of the 60,070 requests failed.

## How we saw it

In the first run, not at all. We expected a new app pod that can't start next to the old ones. The release never got that far:

- The job that creates the database tables uses the same image and runs before the app. Its pod couldn't start (`ErrImagePull`, 9 seconds after the release).
- Argo CD waited for the job, without a limit. It still called the app *Healthy*, because the old pods were fine.
- No alert fired in three minutes. The usual Kubernetes alert for this case waits an hour.

## How it was fixed

Going back to the old tag was not enough. Argo CD showed *Synced* and *Healthy*, but it was still waiting for the old job, and **the next release didn't start**. Deleting the job didn't help either. Only ending the running sync did, which is what **Terminate** does on the web page of Argo CD.

## What we changed afterwards

- **An alert**, `TablesJobStuck`, in [monitoring.yaml](../chart/templates/monitoring.yaml). It fired 1:32 after the release.
- **A time limit for the job** in [create-tables.yaml](../chart/templates/create-tables.yaml). It gives up after three minutes, and the sync can end.
- **Fewer retries** in [argocd-app.yaml](../cluster/argocd-app.yaml). The time limit alone was not enough: Argo CD started the same broken version again, by default up to five times. Now it tries once more, and takes the newest commit for that.

We tested the last point with real commits on a test branch. The fix was pushed a minute after the wrong tag, and it was in the cluster 3:43 after the wrong tag.

With the script it takes longer, about seven minutes. A retry picks up a new commit, but not a changed parameter, so the script has to wait for both attempts.

Repeat it with `uv run incidents/3_missing_image.py`. Argo CD keeps running, because it does the release.
