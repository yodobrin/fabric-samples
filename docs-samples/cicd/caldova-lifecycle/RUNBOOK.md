---
title: Release the Caldova report change
date: 2026-12-31
status: preview
tags: [fabric, git, deployment-pipelines]
---

# Release the Caldova report change

**Returning after a break?** [Reopen the original clone](SETUP.md#pause-and-resume-the-tutorial).
If Preview already tracks `feature/aged-recalls`, check **Monitor** instead
of branching out again. After a merge, reopen the run for that commit.
If it timed out, [check what completed](#failure-evidence-and-cleanup)
before retrying.

**Developer:** Start with the [completed rehearsal](SETUP.md#5-rehearse-through-test).
Match the run to `origin/dev`, check Dev is clean and Preview empty,
and confirm three ongoing recalls and one aged recall in Dev. Don't
repeat setup, change release settings or move `CALDOVA_BASE`.

This exercise writes to real practice workspaces and replaces tables.
Sign in to Fabric with the account you used for setup.

## 1. Branch out and verify the change

1. From clean Dev, [branch out with a deployment plan][branches] to
   `feature/aged-recalls`. Select the empty workspace by its full name:
   `<your prefix> Preview`, for example, **Caldova Practice Preview**. Choose
   `bronze-silver-gold-semantic` under **Select plan**. Under **Select
   items**, choose **Select all** and verify all 18 items are selected.
   While Fabric shows **Syncing**, open **Monitor** in a separate tab.
   Filter by your Preview workspace and look for `NB_Bronze_Ingest`.
   The plan creates `Caldova_Silver` only after that notebook finishes.
   Notebooks can take longer to start on a smaller capacity such as F2
   or when other jobs share the capacity. [Check the Spark queue](https://learn.microsoft.com/fabric/data-engineering/job-concurrency-queue-monitoring#get-started-with-workspace-monitoring)
   to see whether jobs are waiting for resources. Don't start another
   branch-out while this one is running.

   Inspect Bronze, Silver, Warehouse bootstrap, Gold, validation and
   `NB_Configure_Preview_Source` before refreshing the model. In Preview,
   select **Source control** > **Refresh**. Expect no **Updates** and only
   the model under **Changes**. If `Caldova_Gold`
   shows **Uncommitted**, stop and [check the Warehouse project](SETUP.md#if-the-warehouse-is-uncommitted-after-import).
   Don't include an unexpected project or publish profile change in the
   pull request. The table already has the nullable column.
2. [Make and review the change](examples/README.md). Check Preview's
   source before processing. Commit only `NB_Gold_Publish` in Fabric.
   Leave the model's source change in Preview. In the local clone, add
   the regression test to that branch with `python examples/prepare-fix.py`.
3. Open a PR from `feature/aged-recalls` to `dev`. Verify that the hosted
   checks list only the Gold notebook and show `aged=2` for `Default/dev`
   and `aged=1` for `test/prod`. Confirm the Dev connection hasn't changed.
   Have the team lead compare the calculation, card and both counts with the
   proposed change in `tests/solution.json`. Keep auto-complete off.

### Merge the verified change

Confirm the latest verified run matches `dev`, no release is active,
and only the Gold comparison and solution test changed. Check `target`
is `production` and `state` is `feature`. When checks and review pass,
have someone other than the Production approver squash merge into `dev`.
Record the resulting commit ID. Don't merge another change during release.

## 2. Decide whether to promote

Both runners run [the same CI](scripts/ci.py). `fabric-cicd` identifies
changed items since the squash commit's first parent. Git independently
checks the original anchor, changed paths and clean checkout. The Test job
requires the previous successful checkpoint for this installation. For
the fix, that parent is the rehearsal commit. For a later layout-only PR,
the selected item is the report, not the notebook. The layout PR must add
the new `cardPosition` assertion and keep the corrected counts.
The report, Warehouse, bootstrap notebook and model must already
exist and be paired. None moves with the Gold fix.
This is not a general dependency resolver. A full deploy is never the
fallback for missing history, a deletion or an unexpected change.

Wait for the `caldova-test` review in GitHub Actions or the
`caldova-practice` environment approval in Azure Pipelines. If the run
doesn't pause, stop and check the environment protections in [setup](SETUP.md).

1. Match `release.json` in the `release` artifact to the merge SHA and
   the Gold notebook. Confirm that `dev` still points to that commit.
2. In Dev, open **Source control**. Start from the verified parent
   revision. Expect only the Gold notebook in the manifest. Stop
   for conflicts, local edits, deletions or any other changes.
   As the operator, select **Update all** and
   wait for it to finish. Confirm there are no pending changes. Keep Dev
   unchanged through deployment. Run `PL_Orchestrate_Recall_Medallion`,
   wait for refresh and select **Refresh visuals** in the unfiltered Dev
   report. Expect **3 ongoing and 2 aged**. Stop on a mismatch.
3. Approve only the waiting Test handoff for that run. In Azure Pipelines,
   select **Approve** on the `caldova-practice` environment check. When
   **Test** succeeds, leave **Review** paused until you verify Test.
   **Resume** starts the **Production** job.

[The shared runner](scripts/release.py) reads Dev Git status. It stops if
the check fails, either Git head differs from the merge SHA or changes
remain. It never updates Dev. It checks the Dev model against the PR's
expected results before calling [Deploy Stage Content][deploy] with
only the Dev Gold notebook ID. It rechecks Git status, pairing and bindings, then
runs the data pipeline and validation with `EXPECTED_STATE=feature` in Test.
The plan's default `baseline` check expects the original strict comparison. It must
not replace the feature check. The runner queries the
model and saves `test-receipt.json` with the selection, deployment evidence,
job IDs and results. The runner doesn't use `fabric-cicd` to call the
deployment pipeline.

**Dev operator:** Compare the receipt with the Test Warehouse totals and
deployment history. Confirm Production still shows the original report.
Share the run link and results with the analyst and project manager.

**Analyst:** Match the receipt to the merge commit. Open the unfiltered
Test report. If it was already open, select **Refresh visuals**.
Confirm **Ongoing Recalls = 2** and **Ongoing 90+ Days = 1**.
The Test window excludes the October recall. Share the run link and your
results with the project manager.

**Project manager:** Compare the analyst's results with the receipt for
that run. Reject the release if confirmation is missing, the results differ,
or Test changed.

- **Azure Pipelines:** In the same run, expand **Release** and select
  **Review** to open the manual validation. Select **Reject** to stop.
  To approve Production, select **Resume**. This starts the **Production**
  job without another prompt. After 24 hours the task rejects a pending request.
- **GitHub Actions:** Select **Review deployments**, choose only
  `caldova-production`, and select **Approve and deploy**.

After approval the runner checks Test again, uses the **Test** Gold notebook
ID, and repeats processing and checks in practice Production.
Wait for the Production job to succeed. Open the Production report and
verify the same cards. If it was already open, select **Refresh visuals**.

A later merge to `dev` doesn't change Test by itself. A second deployment
or a manual Test edit can. The API copies **current stage content**, not a
snapshot of the Git commit. The lock serializes this runner only. Restrict
Test writes, use one runner, and don't edit Test during approval. Deployment
timestamps and model queries cannot detect every portal edit. If in doubt,
reject, restore the reviewed content, retest and request fresh approval.

### Try a report-only change after the fix

Start from the verified Production release on `dev`. In a new branch,
give the aging label more room. In `workspace/Caldova_Drug_Recall_Overview.Report`,
open `definition/pages/caldovaRecallOverview/visuals/6cbf05bb0d702e43e206/visual.json`.
Change only `position.width` from `232` to `242`.
Copy the full updated `position` object into a new top-level `cardPosition`
property in `tests/solution.json`. Keep the day-90 test and totals.

Review and squash merge both files together. Follow the same approvals,
but expect **only the report** in the selection and in Dev's updates.
Check the wider card and unchanged corrected counts in Dev and Test
before approving Production, then in Production. CI checks the saved
layout, not the rendered report. For an offline example, see
[the rehearsal](examples/rehearse.py).

## Failure, evidence and cleanup

- A timeout isn't a rollback. Check the logged operation and job IDs in
  Fabric before retrying. Never blindly repeat a deployment. If definitions
  moved but processing failed, repair the binding or access first, then
  rerun the target checks. Don't manufacture a receipt or bypass approval.
- If `dev` advanced, stop and review the newer run. If Dev isn't clean
  or the sync failed, reconcile Dev before retrying. A failed post-deploy Git
  check means definitions might already be in Test. Inspect deployment
  history and retest before approving anything.
- If a checkpoint is missing, check the previous run, provider read
  permissions, retained artifacts, anchor and workspace IDs. A failed,
  skipped or unverified release isn't a baseline. Don't bypass the gate
  by changing the anchor. Preserve the evidence and reconcile the stages
  with the owner before a new attempt. A direct commit outside `workspace/`
  doesn't start a release and breaks the chain. The runner checks up to
  100 recent matching runs. Only initial setup can use an earlier successful
  manual baseline for the same commit and installation.
- If you can't recover the same run, stop the exercise. Preserve the run
  and stage history. Disable releases, then start from the original ZIP
  in a new private repository and new disposable workspaces. Don't reuse
  a partially deployed environment. If Fabric changed the comment on sync,
  report that difference and wait for a corrected sample before restarting.
- If pairing or scope
  differs, stop and reconcile the baseline. Do not unassign a workspace
  to fix pairing: that can discard deployment rules and history.
- For each provider retain the PR and run links, SHA, selected items, job
  results, approval outcome and report evidence privately. Confirm a
  rejected approval leaves Production unchanged. A local pass doesn't
  verify hosted YAML execution, workload identities or report rendering.
- Disable releases after the exercise. For a Terraform-managed pipeline,
  set `enabled = false` and apply the CI configuration again. After all
  runs finish, [remove the Azure Repos Git reader](SETUP.md#recovery-and-rotation)
  and [remove the release resources](infra/terraform/azure-devops/README.md#clean-up)
  if you created them. Export logs, artifacts and approval evidence
  before deleting a pipeline. Run links might stop working.
  To retire the disposable repository, review
  `terraform -chdir=infra/terraform/azure-devops-ci plan -destroy` and
  use `terraform -chdir=infra/terraform/azure-devops-ci destroy` only
  for the practice pipeline and its policies. This removes branch protection.
- Preserve your work. Disconnect
  Preview. If Terraform created it, let Terraform remove it during
  [cleanup](infra/terraform/README.md#clean-up). Otherwise, remove Preview
  manually only if you created it for disposal.
  Disconnect Dev yourself only if you connected it manually.
  Remove practice-only connections and identity grants you created manually.

See [Fabric lifecycle best practices][practices] for branch isolation,
environment-specific sources, related items and production access.

[branches]: https://learn.microsoft.com/fabric/cicd/git-integration/manage-branches
[deploy]: https://learn.microsoft.com/rest/api/fabric/core/deployment-pipelines/deploy-stage-content
[practices]: https://learn.microsoft.com/fabric/cicd/best-practices-cicd

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
