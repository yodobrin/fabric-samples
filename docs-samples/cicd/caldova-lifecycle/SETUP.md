---
title: Set up the Caldova sample
date: 2026-12-22
status: preview
tags: [fabric, git, terraform, deployment-pipelines]
---

# Set up the Caldova sample

Sign in to [Microsoft Fabric](https://app.fabric.microsoft.com/) with
your Fabric account. Confirm you're in the practice tenant and can create
workspaces on the intended capacity, use Git integration and create a
deployment pipeline. Use only disposable workspaces. The sample replaces
tables and consumes capacity. Keep releases disabled during setup.

## Fabric setup

Obtain approval for the practice workspaces and a dedicated release
identity. Use the same tenant for Fabric and Azure CLI.

## 1. Create a private practice repository

Use **one** provider per installation. Put the sample's tracked files at
the root of an empty private GitHub or Azure Repos repository on `dev`.
Include `.github`, `.gitignore`, `.platform` files and the MIT license.
Don't copy `.venv`, `.git`, Terraform state or local credentials.
Confirm that `git ls-files .github workspace` lists both workflow YAML files,
the composite action and the Fabric `.platform` files. Push the template
and set `dev` as the default branch in the private repository. Protect it
with independent PR review and require the validation job described under
[GitHub Actions](#github-actions) or [Azure Pipelines](#azure-pipelines).
Review workflow and script edits as code.

Work from your private checkout on `dev`. Use Git 2.30 or later, Python
3.11, Terraform 1.8 or later (below 2.0) and Azure CLI. If `python`
doesn't start Python 3.11, use `python3.11` in Bash or `py -3.11` in
PowerShell 7.2 or later. The hosted jobs install the test dependencies.

### Provision the workspaces

Follow [Terraform setup](infra/terraform/README.md), starting with local
validation. Return to the sample root afterward. The human operator creates
the three workspaces and deployment pipeline on an existing Fabric capacity.
Check the names, assignments, runner grants and Terraform outputs. Connect
**only Dev** to `dev`, folder `/workspace`. Enable Git integration and
Deployment Plans for the practice group. The exercise needs public cloud
endpoints and a separate workspace for branch-out.

## 2. Build Dev as the original team would

1. Import from Git in Dev. Check the 14 base items against the
   [manifest](sample-manifest.json). In `VL_Caldova`, select `dev` or leave
   Default active. Both start on October 1.
2. Run `NB_Bootstrap_Warehouse`. Check that `Caldova_Gold` contains
   `dbo.monthly_recall_summary`. Wait for the SQL endpoint to become ready.
   Don't start the full data pipeline yet: its last activity needs the model.
3. Copy the Dev Warehouse **item ID** and **SQL endpoint hostname**, not the
   workspace ID or a connection string containing credentials. In your
   private checkout, set `WAREHOUSE_ID` and `SQL_HOST` to those values
   as shell variables. Create the branch and configure the model in
   **one** shell.

   Bash:

   ```bash
   git switch -c setup/presentation
   python scripts/configure-presentation.py \
     --warehouse-id "$WAREHOUSE_ID" \
     --warehouse-sql-endpoint "$SQL_HOST"
   ```

   PowerShell (use `$WAREHOUSE_ID` and `$SQL_HOST`):

   ```powershell
   git switch -c setup/presentation
   python scripts/configure-presentation.py `
     --warehouse-id "$WAREHOUSE_ID" `
     --warehouse-sql-endpoint "$SQL_HOST"
   ```

   In either shell, check that only the three new folders are staged:

   ```text
   git add workspace
   git diff --cached --stat
   git commit -m "Bind the recall model to the Dev Warehouse"
   git push -u origin setup/presentation
   ```

4. After review and successful PR checks, merge into `dev`. Update Dev
   from Git. Verify all
   17 items, including the report, model and full Deployment Plan. The
   generated model is private. The script refuses to overwrite it.
5. Check the report points at the Dev model and that its `DatabaseQuery`
   uses the Dev SQL host and Warehouse ID. Configure the model connection
   with a fixed identity that can read that Warehouse. For the automated
   DAX check, avoid SSO and row-level security [limitations][query].
6. Run `PL_Orchestrate_Recall_Medallion` with the defaults, then
   `NB_Validate_Environment` in `gate` mode. Expect `PASS`, four total and
   three ongoing recalls. Open the report. No aging card exists yet.

The pipeline passes the active library values to Bronze, runs Silver and
Gold, then refreshes the local model once. Standalone Bronze post-actions
use Dev defaults. Do not substitute a plan run for the pipeline in Test.

## 3. Seed Test and Production once

Use the deployment pipeline in Fabric, **not** separate Git imports.
Complete Dev to Test before repeating from Test to practice Production.

1. Deploy the baseline definitions, including the data pipelines, library,
   notebooks, storage, model and report. Verify pairings in the comparison
   view. Do not pair by matching names alone. The two plans are for setup
   and branch-out, not prerequisites for a stage deployment.
2. Select `test` or `prod` in the target `VL_Caldova`. Both start on
   November 1. Check that each pipeline activity uses local notebooks.
3. Direct Lake on SQL [doesn't automatically switch sources][binding].
   In the target stage's [deployment rules][rules], add a data source rule
   for the semantic model. Map its SQL server and database to the target
   Warehouse hostname and item ID. Redeploy the model to apply the rule.
   Configure its fixed-identity connection. Verify the report's model and
   the model's source before processing. Stop if either is upstream.
4. Run bootstrap, the full data pipeline and the validator in that order.
   Check five Bronze rows, three accepted, one rejected, two Gold groups,
   three total recalls and two ongoing. Repeat the load: no counts should
   change. Save the validator output and an unfiltered report screenshot.

## 4. Set up the runner and check the baseline

Use a dedicated Entra application and federated credentials. Scope the
service principal to the practice resources. Enable Fabric public API,
deployment pipeline and Power BI [Execute Queries][query] access for it.
Verify execution rights, model Read and Build, connection access, OneLake
and Warehouse access. The runner must be able to deploy the selected item
types. Check the identity used by notebook activities, not just the caller.

The operator updates Dev from Git. The runner only reads [Git status][status]
to verify the commit and check for pending changes. The operator's Git
login doesn't carry over. Create or share a read-capable
[Git provider connection][git] for the private repo. As the runner, set
[My Git Credentials][credentials] in Dev to `ConfiguredConnection` with
that connection ID. Automatic credentials don't work for service principals.
Never put tokens in variables, YAML or Terraform state.

Set these nonsecret variables in the chosen provider. Use the reviewed
Terraform outputs and the commit ID of the verified baseline:

| Variable | Value |
|---|---|
| `CALDOVA_PIPELINE_ID` | `deployment_pipeline_id` |
| `CALDOVA_DEV_ID` | `workspace_ids.Dev` |
| `CALDOVA_TEST_ID` | `workspace_ids.Test` |
| `CALDOVA_PROD_ID` | `workspace_ids.Production` |
| `CALDOVA_BASE` | Full SHA of the verified, configured `dev` |
| `CALDOVA_ENABLED` | `false` during setup |

### GitHub Actions

Require [Caldova PR](.github/workflows/ci.yml) on `dev`. Create environments
`caldova-test` and `caldova-production` restricted to protected `dev`.
Set the Dev operator as a required reviewer on `caldova-test`. This pauses
the Test job for the operator to sync Dev. The manual baseline job uses
the same environment, so it also needs operator approval.
Require an independent reviewer on `caldova-production` and prevent
self-review. Don't include the Dev operator among production reviewers.
Use a GitHub plan that supports these protections in private repositories.
Configure [OIDC][oidc] for each environment subject and set `AZURE_CLIENT_ID`
and `AZURE_TENANT_ID`. Azure Identity requests fresh GitHub assertions
when needed. The [release workflow](.github/workflows/release.yml)
uses one concurrency group across Test and the Production approval.

### Azure Pipelines

Create a pipeline from [azure-pipelines.yml](azure-pipelines.yml). Use it
as required build validation on the Azure Repos `dev` branch. Create an
Azure Resource Manager workload identity service connection named
`caldova-practice` with the runner application and an authorized subscription.
Restrict it to this pipeline and enforce a protected `refs/heads/dev`
branch control check on the connection itself. PR builds must not use it.
The Azure CLI task supplies the connection IDs; `AzurePipelinesCredential`
uses the job token to renew assertions only in that task.
On the `caldova-practice` **environment**, add an approval check for the
Dev operator and an exclusive lock. The approval pauses the `Release`
stage before Test. The manual `Baseline` stage doesn't use this environment.
Set `CALDOVA_APPROVERS` to an independent reviewer or group that doesn't
include the Dev operator. The lock covers
the release stage, including its server-side manual validation. Ensure
hosted job time limits allow the Spark runs. Restrict who can edit checks,
queue runs and override variables.

### Exercise the selected identity

On configured `dev`, choose **Run workflow** in *Caldova practice release*
or **Run pipeline** in Azure Pipelines. A manual run checks the baseline
only, even when releases are enabled. Check all three model results in the
log. This checks Git status, stage assignments, pairings, bindings and
model queries, not the ability to deploy or execute jobs. Stop if the
runner can't read Git status. Don't substitute a personal credential.

**Ready to start:** Dev shows three ongoing recalls. Test and Production
each show two. No report has the aging card yet. The hosted baseline check
passed and releases are still disabled. [Run the change](RUNBOOK.md).

[binding]: https://learn.microsoft.com/fabric/cicd/deployment-pipelines/understand-the-deployment-process
[rules]: https://learn.microsoft.com/fabric/cicd/deployment-pipelines/create-rules
[git]: https://learn.microsoft.com/fabric/cicd/git-integration/git-automation
[credentials]: https://learn.microsoft.com/rest/api/fabric/core/git/update-my-git-credentials
[status]: https://learn.microsoft.com/rest/api/fabric/core/git/get-status
[query]: https://learn.microsoft.com/rest/api/power-bi/datasets/execute-queries-in-group
[oidc]: https://learn.microsoft.com/azure/developer/github/connect-from-azure-openid-connect

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
