---
title: Try a Test-only deployment plan
date: 2026-12-30
status: experimental
tags: [fabric, deployment-plans]
---

# Try a Test-only deployment plan

This optional **beta experiment** replaces the normal Test processing calls.
It hasn't been run against Fabric. Use a separate disposable installation,
not the one you intend to promote to Production. Finish the ordinary setup
rehearsal first. Stop before merging the day-90 correction.

1. Have the owner verify the release identity can deploy, read the plan
   and item definitions, list jobs, and run both actions. For delegated
   access, [plan attachment][automation] adds `Item.Execute.All` to
   `Pipeline.Deploy`. Reading the plan definition requires `Item.ReadWrite.All`.
   For app identities, verify tenant policies, item support, pipeline Admin,
   workspace and job permissions separately. Don't broaden a live identity.
2. In Test, confirm `VL_Caldova` uses `test`, check the local Warehouse,
   model and report bindings, and pause unrelated jobs and edits.
   Create a **separate Test deployment plan** using [this definition](test-plan.yml)
   as the reference. Use the Test items' logical IDs, not their physical
   item IDs. Keep just the `PublishGold` group for `NB_Gold_Publish`.
   Add `ProcessTest` to execute `PL_Orchestrate_Recall_Medallion`, then
   `ValidateTest` to execute `NB_Validate_Environment` with `EXPECTED_STATE`
   set to `feature`. Chain the actions. The first loads the target data and
   refreshes the model. The branch-out plan instead attaches actions to
   the Warehouse. Don't add the Warehouse to the selection.
3. Set the protected, nonsecret pipeline or Actions repository variable
   `CALDOVA_EXPERIMENT_PLAN` to that existing Test plan's **item ID**.
   Use an installation that lets the owner control this variable outside
   the PR. Don't use queue-time overrides. Keep it set through the run.
   Squash the reviewed day-90 PR. Confirm `release.json` lists only Gold,
   `testPlan` matches the Test item ID and `target` is `test`. If any
   differ, reject the run. Complete the usual Dev checks and Test approval.
4. Inspect the deployment and Monitor. The request keeps `items`, adds
   `?beta=true` and `options.deploymentPlan` with `referenceType: ByItemId`.
   The runner checks the exact Test plan and active value set before
   deployment. It won't start duplicate jobs or fall back to a normal deploy.
   The runner waits up to two minutes for job history to show one completed
   pipeline job followed by one completed validation job. Missing, failed,
   or ambiguous jobs stop the check. The receipt says `Requires manual
   correlation`: match both job IDs to the actions for that deployment
   operation. If you can't establish that link, record the result as
   inconclusive. Job history alone can't prove which operation ran them.
5. Refresh the unfiltered Test visuals. Expect **2 ongoing and 1 aged**.
   Verify that no Production review, deployment or next-release checkpoint
   occurred. Remove the experiment variable after the run. Don't continue
   this installation into Production.

For a negative trial in a separate disposable installation, arrange a
controlled processing failure with the owner. Confirm validation doesn't
run, the deployment fails and no receipt is issued. Failed actions don't
roll back completed work. Inspect operation history and job IDs before
recovery. Never rerun a deployment to resolve delayed evidence.

[automation]: https://learn.microsoft.com/fabric/cicd/deployment-plan/deployment-plan-automation

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
