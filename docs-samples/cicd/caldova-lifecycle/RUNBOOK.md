---
title: Release the Caldova report change
date: 2026-12-22
status: preview
tags: [fabric, git, deployment-pipelines]
---

# Release the Caldova report change

Operations needs to see how many ongoing recalls are at least 90 days old.
Start from the [verified baseline](SETUP.md) in your private repository.
Dev should show three ongoing recalls, Test and practice Production two
each. None should have the aging card. If that's not what you see, stop
and reconcile the baseline before branching.

This exercise writes to real practice workspaces and replaces tables.
The live steps still need validation. For a local-only rehearsal, use
[Install and rehearse](SETUP.md#install-and-rehearse) instead.

## 1. Branch out and demonstrate the fix

1. From clean Dev, [branch out][branches] to `feature/aged-recalls` and a
   new disposable workspace. Choose `bronze-silver-gold-semantic` as the
   Deployment Plan. Inspect Bronze, Silver, Warehouse bootstrap, Gold and
   validation results before using the model. The plan orders dependencies;
   it doesn't rewrite a literal Dev SQL connection. Keep the Dev window.
2. Follow the [change exercise](examples/README.md). Show the failing
   `> 90` check, then the passing `>= 90` check. Push only the five files.
   Update the feature workspace, not Dev. If its model still targets Dev,
   edit `DatabaseQuery` in the **feature workspace only** to use its local
   Warehouse and configure its connection. Don't commit this local binding.
   Verify the feature report after the load: three ongoing, two aged.
3. Open the PR. Check the SQL schema, bootstrap migration, Gold calculation,
   model measure and report card together. The generated Dev connection
   must not change. Require green CI and review. Now set `CALDOVA_ENABLED`
   to `true` and merge. Keep `CALDOVA_BASE` pinned to the baseline.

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
   five items. Confirm that `main` still points to that commit.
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

**Before approval**, match the receipt to the reviewed SHA. Open Test and
check **Ongoing Recalls = 2** and **Ongoing 90+ Days = 1**. Verify that
Production still shows the baseline. Reject if anything changed in Test.
After approval the runner checks Test again, uses **Test** item IDs for the
same five items, and repeats processing and checks in practice Production.
Open the Production report and verify the same cards.

A later merge to `main` doesn't change Test by itself. A second deployment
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
- If `main` advanced, stop and review the newer run. If Dev isn't clean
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
  after review, disconnect Dev and follow [cleanup](infra/terraform/README.md).
  Remove practice-only connections and identity grants you created manually.

See [Fabric lifecycle best practices][practices] for branch isolation,
environment-specific sources, related items and production access.

[branches]: https://learn.microsoft.com/fabric/cicd/git-integration/manage-branches
[deploy]: https://learn.microsoft.com/rest/api/fabric/core/deployment-pipelines/deploy-stage-content
[practices]: https://learn.microsoft.com/fabric/cicd/best-practices-cicd

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
