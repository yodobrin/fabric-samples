---
title: Release the Caldova report change
date: 2026-12-23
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
   `feature/aged-recalls` and a new disposable workspace. Choose
   `bronze-silver-gold-semantic` under **Select plan**. Under **Select
   items**, choose **Select all** and verify all 17 items are selected.
   Inspect Bronze, Silver, Warehouse bootstrap, Gold and
   validation results before using the model. The plan orders dependencies;
   it doesn't rewrite a literal Dev SQL connection. Keep the Dev window.
   In the new workspace, select **Source control** > **Refresh** before
   editing. Check that **Changes** and **Updates** are empty. If `Caldova_Gold`
   shows **Uncommitted**, stop and [check the Warehouse project](SETUP.md#if-the-warehouse-is-uncommitted-after-import).
   Don't include an unexpected project or publish profile change in the
   pull request. The exercise changes the table SQL intentionally.
2. [Apply the supplied change](examples/README.md). Push only the five files.
   Update the feature workspace, not Dev. In **Lineage view**, verify the
   report uses the local model. Check `DatabaseQuery` in that model. If it
   still targets Dev, change the SQL hostname and Warehouse ID in the
   **feature workspace only**. Don't commit this local binding.
   Configure the connection and reopen **Gateway and cloud connections**.
   Match both server and database to the feature Warehouse. If either
   differs or is unknown, stop before running the pipeline, refreshing
   the model, or using any report counts. The two workspaces can show
   the same totals even when the source is wrong.
   After verification, run `NB_Bootstrap_Warehouse`, then
   `PL_Orchestrate_Recall_Medallion` and `NB_Validate_Environment` in
   `gate` mode. Verify the feature report: three ongoing, two aged.
3. Open a PR from `feature/aged-recalls` to `dev`. Verify that the hosted
   checks list the five expected items and show `aged=2` for `Default/dev`
   and `aged=1` for `test/prod`. Confirm the Dev connection hasn't changed.
   Have the team lead compare the five items and both counts with the
   proposed change. After the checks pass and the lead approves, have the
   owner verify `CALDOVA_BASE` and the Production approver (`CALDOVA_APPROVERS`
   in Azure Pipelines) before setting `CALDOVA_ENABLED` to `true`. Have
   someone other than the project manager merge the PR.

## 2. Decide whether to promote

Both runners run [the same CI](scripts/ci.py). `fabric-cicd` identifies
changed items. Git independently checks the base, changed paths and clean
checkout. Release mode allows exactly the five exercise files and items.
This is not a general dependency resolver. A full deploy is never the
fallback for missing history, a deletion or an unexpected change.

Wait for the `caldova-test` review in GitHub Actions or the
`caldova-practice` environment approval in Azure Pipelines. If the run
doesn't pause, stop and check the environment protections in [setup](SETUP.md).

1. Match `release.json` in the `release` artifact to the merge SHA and
   five items. Confirm that `dev` still points to that commit.
2. In Dev, open **Source control**. Start from the verified `CALDOVA_BASE`
   revision. Expect only the five modified items in the manifest. Stop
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
runs bootstrap, the data pipeline and validation in Test. It queries the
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
same five items, and repeats processing and checks in practice Production.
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
- Disable releases after the exercise. Remove the separate feature workspace
  after review and follow [cleanup](infra/terraform/README.md#clean-up).
  Disconnect Dev yourself only if you connected it manually.
  Remove practice-only connections and identity grants you created manually.

See [Fabric lifecycle best practices][practices] for branch isolation,
environment-specific sources, related items and production access.

[branches]: https://learn.microsoft.com/fabric/cicd/git-integration/manage-branches
[deploy]: https://learn.microsoft.com/rest/api/fabric/core/deployment-pipelines/deploy-stage-content
[practices]: https://learn.microsoft.com/fabric/cicd/best-practices-cicd

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
