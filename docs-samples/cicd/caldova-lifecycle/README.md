---
title: "Microsoft Fabric CI/CD: From feature branch to production"
date: 2026-12-28
status: preview
tags: [fabric, cicd, deployment-pipelines]
---

# Microsoft Fabric CI/CD: From feature branch to production

Why does **Ongoing 90+ Days** count only one recall when two qualify?
Branch out from Dev with a deployment plan. Correct the calculation in
Preview and prove the result in the Power BI report. After review, use
GitHub Actions or Azure Pipelines to call a Fabric deployment pipeline
and promote just the Gold notebook.

**You need a Microsoft Fabric account and access to a capacity.** Sign in
to [Fabric](https://app.fabric.microsoft.com/home?experience=fabric-developer)
in your practice tenant.
Your first goal is to open `Caldova_Drug_Recall_Overview` in Dev.
On the **Recall Overview** page, look for four total recalls, three
ongoing recalls, and **1** on **Ongoing 90+ Days**.

**Preview:** The end-to-end release hasn't been verified yet.
Use only dedicated practice workspaces, never business data. The sample
replaces tables, even in the practice workspace named Production.

## Start here

- **Following the Learn practice path on `lab/start`?** Stay in the tutorial.
  Use the same
  [named setup](infra/terraform/README.md#name-your-workspaces) and
  stop at pull request review. Don't switch to `dev` or configure a release.
- **Running the full release?** [Set up the practice environment](SETUP.md).
  [Terraform](infra/terraform/README.md#choose-how-to-connect-dev)
  requests an initial sync of `/workspace` from the protected `dev`
  branch into a new Dev workspace. Verify all 15 items, including `baseline`.
  To connect manually in Fabric instead, set `dev_git = null` before
  provisioning. Verify the original report in Dev, Test and practice Production.
- **Baseline verified?** [Run the change](RUNBOOK.md). Branch out with a
  deployment plan, compare the reports and review the PR checks.

## What to expect

The sample uses fictional reports as of December 31, 2024. Silver rejects one
malformed row and keeps the latest report for each recall. A is exactly 90
days old. B is 89. C was closed by a later report. D is open but appears
only in the October window. The window filters **report date**; age uses
**initiation date**.

| Check | Dev window and Preview | Test and Production |
|---|---:|---:|
| `VL_Caldova` start | Oct 1 | Nov 1 |
| Bronze reports including reject | 6 | 5 |
| Silver accepted / rejected | 4 / 1 | 3 / 1 |
| Gold monthly groups | 3 | 2 |
| Total Recalls | 4 | 3 |
| Ongoing Recalls | 3 | 2 |
| Ongoing 90+ Days (before) | 1 | 0 |
| Ongoing 90+ Days (after processing the fix) | 2 | 1 |

All windows end before January 1, 2025. A green job alone isn't the result:
open **Recall Overview** with no filters and compare the cards to this table.

## How the solution fits together

The [inventory](sample-manifest.json) lists 15 portable items in `workspace/`
and three [presentation templates](templates/presentation/) that become part
of the workspace after the Dev Warehouse exists.

| Component | Responsibility |
|---|---|
| Bronze and Silver Lakehouses | Store reports, distinct recalls and rejects |
| `Caldova_Gold` Warehouse | Serve the grouped summary to Direct Lake |
| Eight notebooks | Resolve items, bootstrap, transform, bind, refresh and verify |
| Two data pipelines | Run the full load and model refresh, or refresh only the model |
| `VL_Caldova` | Supply the active reporting window and record cap |
| Two deployment plans | Illustrate dependencies and prepare Preview |
| Semantic model and report | Define measures and display the recall overview |

A Deployment Plan orders work **inside** a workspace. The medallion data
pipeline loads data and refreshes the model. The Fabric deployment pipeline
copies definitions **between** workspaces. It doesn't copy their data.

## How the sample plans work

Both plans come with the sample. You don't need to create them or look
up IDs in Fabric. The initial Git sync brings in [baseline][base-plan]
without running it. It shows how Bronze, Silver and Gold depend on each
other. The [setup script](scripts/configure-presentation.py) copies the
[full plan][full-plan] alongside the model and report. It changes the
model's Warehouse connection, not the plan's logical IDs.

To see how you'd [build a plan on the Fabric canvas][author], open
`baseline` in Dev after the first sync. In the `Caldova_Bronze_Lakehouse`
group, find `Caldova_Bronze`. Under **Actions after**, look for
`NB_Bronze_Ingest`. Follow the dependency that makes Silver wait for
Bronze. You don't need to run or edit the plan. Saving a plan in Fabric
assigns logical IDs to referenced items that don't have them yet.
Committing records the links in Git.

Compare the first group in `plan.yml` with the item files:

- `logicalId` matches `config.logicalId` in the [lakehouse metadata][bronze].
- `postActions[0].job.logicalId` matches `config.logicalId` in the
  [notebook metadata][ingest].
- Silver's `dependsOn` names the Bronze group. It specifies order, not
  another item ID.

The full plan adds the semantic model after Gold. A model post-action
runs `NB_Configure_Preview_Source` before the report group. It switches
the model to the local Warehouse and verifies the Automatic SQL connection.
You refresh the model separately. Use this plan only in the practice
workspace named `<prefix> Preview`. Keep the supplied IDs
intact. An item ID from a workspace URL isn't a Git logical ID.

[base-plan]: workspace/baseline.DeploymentPlan/plan.yml
[full-plan]: templates/presentation/bronze-silver-gold-semantic.DeploymentPlan/plan.yml
[bronze]: workspace/Caldova_Bronze.Lakehouse/.platform
[ingest]: workspace/NB_Bronze_Ingest.Notebook/.platform
[author]: https://learn.microsoft.com/fabric/cicd/deployment-plan/how-to-create-deployment-plan

`Caldova_Drug_Recall_Overview` is a one-page report on drug recalls
from the Caldova Gold Warehouse. The card, measure and Warehouse column
already exist. The local model address stays in Preview. Only the Gold
calculation goes into review.

The code and synthetic fixture are covered by the MIT license in the
`microsoft/fabric-samples` repository root.

## Maintainer checks

For offline regression testing on an unconfigured copy, see the
[Windows validation guide](windows-validation.md#2-rehearse-locally).
These checks don't verify a Fabric deployment.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
