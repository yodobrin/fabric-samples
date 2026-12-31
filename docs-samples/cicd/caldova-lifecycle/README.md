---
title: "Microsoft Fabric CI/CD: From feature branch to production"
date: 2026-12-31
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

**Review candidate:** An earlier Azure Pipelines walkthrough reached
practice Production. Neither provider has run this revision end to end.
Use only dedicated practice workspaces, never business data. The sample
replaces tables, even in the practice workspace named Production.

## Start here

**Working over several sessions?** Keep the original clone and the
`caldova-infra` folder beside it. A new clone won't restore Terraform
state. See [Pause and resume the tutorial](SETUP.md#pause-and-resume-the-tutorial)
before closing your terminal.

1. [Set up Dev](SETUP.md) on protected `dev`. The first import creates
   the Warehouse. A one-time setup pull request adds the model, report
   and deployment plan. Verify the original report in Dev.
2. **Setup owner:** [Prepare Test and Production](SETUP.md#3-seed-test-and-production-once)
   once. Verify the release identity and original reports. Rehearse a
   comment-only notebook change through Test. Hand the verified commit,
   report links and successful run to the developer. Leave Preview empty.
3. **Returning developer:** [Start with the fix](RUNBOOK.md) on
   `feature/aged-recalls`. Include the reviewed solution test with the
   notebook. Squash merge when approved. The operator verifies Dev and
   approves Test. An independent approver reviews the analyst's evidence
   before authorizing Production.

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
already exist. The local model address stays in Preview. Review the Gold
calculation and [solution expectations](tests/solution.json) together.

The code and synthetic fixture are covered by the MIT license in the
`microsoft/fabric-samples` repository root.

## Python command guide

Run commands from the root of your extracted sample. This is a reference,
not a sequence. Follow the tutorial for when to run each command.

### Setup and verification

Use Python 3.11. Only `git-reader.py` in this section needs extra
packages. Install them from `requirements-release.txt` as described
in the Git reader setup.

* **Check the files.** `python scripts/validate-package.py` checks the
  original inventory and templates. Add `--configured` after you generate
  the presentation items to check the expanded inventory and model file.
  Neither mode contacts Fabric.
* **Prepare Azure Repos inputs.** `python scripts/prepare-terraform.py`
  checks the pushed branch and Azure CLI tenant, prompts for capacity and
  workspace names, and creates `../caldova-infra`. It doesn't apply Terraform.
* **Prepare Git access for Azure Pipelines.** In part 3, use
  `python scripts/prepare-terraform.py --git-reader` to prepare the separate
  reader inputs. Follow [Git reader setup](SETUP.md#give-the-release-app-git-access-in-dev)
  before running `python scripts/git-reader.py create`. The helper provisions
  a Fabric connection with an expiring credential, not a password for the
  release app. Use `repair` for a missing grant, `rotate` before expiry
  and `destroy` during cleanup.
* **Get Azure Pipelines release settings.** `python scripts/release-settings.py`
  reads the selected Azure CLI account and the Fabric Terraform outputs.
  Review the operator, tenant, release app and subscription before replacing
  the last five settings in `infra/terraform/azure-devops/terraform.tfvars`.
  Keep the output private. The script doesn't edit files or create resources.
* **Get release variables.** From the clone root at the initial setup commit,
  run `python scripts/release-settings.py --pipeline` for Azure DevOps or
  GitHub Actions. For a pipeline managed by `azure-devops-ci`, run
  `python scripts/release-settings.py --release-block` instead. Both read
  Fabric IDs from Terraform and check `HEAD` and `origin/dev` against
  the remote `dev`. Neither command saves variables or starts a run.
* **Connect the local model.** `python scripts/configure-presentation.py --from-terraform`
  reads the Dev workspace ID from Terraform and looks up `Caldova_Gold`
  in Fabric. It copies the model, report, and full plan into `workspace/`
  and sets the model's SQL address. You still need to commit, push and sync.
* **Get deployment rule values.** `python scripts/verify-report.py Test --rule-values`
  looks up `Caldova_Gold` in Test and prints **Server** and **Database**.
  Replace `Test` with `Production` for the Production rule. This command
  doesn't verify the report or create a rule.
* **Verify the live report.** `python scripts/verify-report.py Dev` uses
  `terraform output` to identify Dev and `az rest` to read Fabric and Power BI
  metadata. It checks the report's model ID and the model's SQL server and
  database against Dev's Warehouse. Replace `Dev` with `Preview`, `Test`, or
  `Production` to check that workspace. Expect `PASS` for the workspace you
  chose. After you apply a cloud connection in Test or Production, add
  `--connection "Caldova Gold Test"` or `--connection "Caldova Gold Production"`
  to check the saved mapping and authentication settings. On `STOP`,
  resolve the mismatch before refreshing. Neither check tests SQL read
  access or changes the workspace.
* **Check the pipeline before running it.** `python scripts/verify-report.py Test --pipeline`
  also reads the deployed `PL_Orchestrate_Recall_Medallion` definition.
  It checks that all four activities are active and compares each workspace
  and notebook ID with the expected target in Test. You need read and write
  permissions on the pipeline.
  The check doesn't start a run. Use `Production` for the next stage.

The scripts that read Fabric Terraform outputs use `../caldova-infra`
by default. If you applied Terraform inside the clone, use
`--from-terraform infra/terraform` with those commands.

### Offline checks and hosted releases

For local checks, use the [maintainer environment](windows-validation.md#2-rehearse-locally)
with Python 3.11, Java 17 and `requirements-ci.txt`. Running these checks
locally is optional. The pull request build runs them on a hosted agent.

* `python scripts/check-data.py` runs the sample transformations in local
  Spark for both reporting windows. Add `--enhanced` to check that Gold
  includes recalls open for exactly 90 days.
* `python scripts/ci.py` runs package, reference, report, unit and Spark
  checks. `--base <commit>` also checks the Git changes against that commit.
  The release job adds `--release` to write the selection to `release.json`.
* `python examples/rehearse.py` starts from an unconfigured sample and
  demonstrates the setup rehearsal, failing boundary case, fix and subsequent
  report-only layout change in a temporary Git repository. It doesn't deploy.

**Hosted workflow only:** The Azure Pipelines `configure-git` target selects
the Git reader connection for the release app. `python scripts/release.py baseline` verifies the
seeded stages and displays model values without asserting totals. The workflow uses `test`
instead of `baseline` to deploy to Test and record `test-receipt.json`.
After approval, `production` verifies that receipt and promotes from Test.
Both deployment targets process data in live practice workspaces.
The [Test-only beta plan experiment](examples/test-plan.md) is separate.

## Maintainer checks

For offline regression testing on an unconfigured copy, see the
[Windows validation guide](windows-validation.md#2-rehearse-locally).
These checks don't verify a Fabric deployment.

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
