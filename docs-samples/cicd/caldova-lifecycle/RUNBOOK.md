---
title: Release the Caldova report change
date: 2026-12-27
status: preview
tags: [fabric, git, deployment-pipelines]
---

# Release the Caldova report change

Start from the [verified baseline](SETUP.md) in your private repository.
Dev should show three ongoing recalls, Test and practice Production two
each. None should have the aging card. If that's not what you see, stop
and reconcile the baseline before branching.

This exercise writes to real practice workspaces and replaces tables.
Sign in to Fabric with the account you used for setup. The live steps
still need validation.

## 1. Branch out and verify the change

1. From clean Dev, [branch out with a deployment plan][branches] to
   `preview/owner`. Select the empty Preview workspace by its full name:
   `<your prefix> Preview` or the custom name you chose during setup. Choose
   `bronze-silver-gold-semantic` under **Select plan**. Under **Select
   items**, choose **Select all** and verify all 17 items are selected.
   While Fabric shows **Syncing**, open **Monitor** in a separate tab.
   Filter by your Preview workspace and look for `NB_Bronze_Ingest`.
   The plan creates `Caldova_Silver` only after that notebook finishes.
   Notebooks can take longer to start on a smaller capacity such as F2
   or when other jobs share the capacity. [Check the Spark queue](https://learn.microsoft.com/fabric/data-engineering/job-concurrency-queue-monitoring#get-started-with-workspace-monitoring)
   to see whether jobs are waiting for resources. Don't start another
   branch-out while this one is running.

   Inspect Bronze, Silver, Warehouse bootstrap, Gold and
   validation results before using the model. The plan orders dependencies;
   it doesn't rewrite a literal Dev SQL connection. Keep the Dev window.
   In Preview, select **Source control** > **Refresh** before
   editing. Check that **Changes** and **Updates** are empty. If `Caldova_Gold`
   shows **Uncommitted**, stop and [check the Warehouse project](SETUP.md#if-the-warehouse-is-uncommitted-after-import).
   Don't include an unexpected project or publish profile change in the
   pull request. The table already has the nullable column.
2. [Make and review the change](examples/README.md). Check Preview's
   source before processing. Keep its connection on `preview/owner`.
   Commit the Gold calculation and Power BI card together in Fabric.
   Copy only that commit onto a review branch based on `dev`.
3. Open a PR from `feature/aged-recalls` to `dev`. Verify that the hosted
   checks list only the Gold notebook and report and show `aged=2` for `Default/dev`
   and `aged=1` for `test/prod`. Confirm the Dev connection hasn't changed.
   Have the team lead compare the calculation, card and both counts with the
   proposed change. After the checks pass and the lead approves, have the
   owner verify `CALDOVA_BASE` and the Production approver (`CALDOVA_APPROVERS`
   in Azure Pipelines) before setting `CALDOVA_ENABLED` to `true`. Have
   someone other than the project manager merge the PR.

## 2. Decide whether to promote

Both runners run [the same CI](scripts/ci.py). `fabric-cicd` identifies
changed items. Git independently checks the base, changed paths and clean
checkout. This exercise expects the marked calculation and one new
Power BI visual. The Warehouse, bootstrap notebook and model must already
exist and be paired. They aren't part of this deployment.
This is not a general dependency resolver. A full deploy is never the
fallback for missing history, a deletion or an unexpected change.

Wait for the `caldova-test` review in GitHub Actions or the
`caldova-practice` environment approval in Azure Pipelines. If the run
doesn't pause, stop and check the environment protections in [setup](SETUP.md).

1. Match `release.json` in the `release` artifact to the merge SHA and
   the Gold notebook and report. Confirm that `dev` still points to that commit.
2. In Dev, open **Source control**. Start from the verified `CALDOVA_BASE`
   revision. Expect only the two items in the manifest. Stop
   for conflicts, local edits, deletions or any other changes.
   As the operator, select **Update from Git** and
   wait for it to finish. Confirm there are no pending changes. Keep Dev
   unchanged through deployment.
3. Approve only the waiting Test handoff for that run. This isn't approval
   for Production.

[The shared runner](scripts/release.py) reads Dev Git status. It stops if
the check fails, either Git head differs from the merge SHA or changes
remain. It never updates Dev. It calls [Deploy Stage Content][deploy] with explicit
Dev item IDs. It rechecks Git status after deployment, checks pairing and bindings, then
runs the data pipeline and validation with `EXPECTED_STATE=feature` in Test.
The plan's default `baseline` check expects blank aging values. It must
not replace the feature check. The runner queries the
model and saves `test-receipt.json` with the selection, deployment evidence,
job IDs and results. The runner doesn't use `fabric-cicd` to call the
deployment pipeline.

**Dev operator:** Compare the receipt with the Test Warehouse totals and
deployment history. Confirm Production still shows the original report.
Share the run link and results with the analyst and project manager.

**Analyst:** Match the receipt to the merge commit. Open the unfiltered
Test report. Confirm **Ongoing Recalls = 2** and **Ongoing 90+ Days = 1**.
The Test window excludes the October recall. Share the run link and your
results with the project manager.

**Project manager:** Compare the analyst's results with the receipt for
that run. Reject the release if confirmation is missing, the results differ,
or Test changed. Otherwise, in Azure Pipelines, open `Review` in the same
run and select **Resume**. After 24 hours the task rejects a pending request.
In GitHub Actions, select **Review deployments**,
choose only `caldova-production`, and select **Approve and deploy**.

After approval the runner checks Test again, uses **Test** item IDs for the
same two items, and repeats processing and checks in practice Production.
Open the Production report and verify the same cards.

A later merge to `dev` doesn't change Test by itself. A second deployment
or a manual Test edit can. The API copies **current stage content**, not a
snapshot of the Git commit. The lock serializes this runner only. Restrict
Test writes, use one runner, and don't edit Test during approval. Deployment
timestamps and model queries cannot detect every portal edit. If in doubt,
reject, restore the reviewed content, retest and request fresh approval.

## Failure, evidence and cleanup

- A timeout isn't a rollback. Check the logged operation and job IDs in
  Fabric before retrying. Never blindly repeat a deployment. If definitions
  moved but processing failed, repair the binding or access first, then
  rerun the target checks. Don't manufacture a receipt or bypass approval.
- If `dev` advanced, stop and review the newer run. If Dev isn't clean
  or the sync failed, reconcile Dev before retrying. A failed second Git
  check means definitions might already be in Test. Inspect deployment
  history and retest before approving anything.
- If pairing or scope
  differs, stop and reconcile the baseline. Do not unassign a workspace
  to fix pairing: that can discard deployment rules and history.
- For each provider retain the PR and run links, SHA, selected items, job
  results, approval outcome and report evidence privately. Confirm a
  rejected approval leaves Production unchanged. A local pass doesn't
  verify hosted YAML execution, workload identities or report rendering.
- Disable releases after the exercise. Preserve your work. Disconnect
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
