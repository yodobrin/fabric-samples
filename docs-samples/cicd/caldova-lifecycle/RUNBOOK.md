---
title: Rehearse the Caldova lifecycle in Fabric
date: 2026-12-20
status: preview
tags: [fabric, git, terraform, deployment-pipelines]
---

# Rehearse the Caldova lifecycle in Fabric

Start with the [local rehearsal and expected results](README.md). The steps
below use real capacity and write data. They have not been run against a
tenant. Obtain approval for the isolated workspaces and the chosen runner
before starting. Keep releases disabled until the baseline passes.

## 1. Create a private practice repository

Use **one** provider per installation. Copy the sample contents to an empty
private GitHub or Azure Repos repository on `main`. Include hidden files.
Confirm that `git ls-files .github workspace` lists both workflow YAML files,
the composite action and the Fabric `.platform` files. Commit the template
before configuring the Warehouse. Protect `main` with PR review and require
the validation job described below. Review workflow and script edits as code.

Follow [Terraform setup](infra/terraform/README.md). The human operator creates
the three workspaces and deployment pipeline on an existing Fabric capacity.
Check the names, assignments, runner grants and Terraform outputs. Connect
**only Dev** to `main`, folder `/workspace`. Enable Git integration and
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
   private checkout, set `WAREHOUSE_ID` and `SQL_HOST` to those values:

   ```bash
   git switch -c setup/presentation
   python scripts/configure-presentation.py \
     --warehouse-id "$WAREHOUSE_ID" \
     --warehouse-sql-endpoint "$SQL_HOST"
   python scripts/ci.py
   git add workspace
   git commit -m "Bind the recall model to the Dev Warehouse"
   git push -u origin setup/presentation
   ```

4. Review and merge the three added folders. Update Dev from Git. Verify all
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

The human's Git login does not carry over. Create or share a read-capable
[Git provider connection][git] for the private repo. As the runner, set
[My Git Credentials][credentials] in Dev to `ConfiguredConnection` with
that connection ID. Automatic credentials don't work for service principals.
Never put tokens in variables, YAML or Terraform state.

Set these nonsecret variables in the chosen provider. Export the four IDs
in your shell too if checking locally. Use the reviewed Terraform outputs:

| Variable | Value |
|---|---|
| `CALDOVA_PIPELINE_ID` | `deployment_pipeline_id` |
| `CALDOVA_DEV_ID` | `workspace_ids.Dev` |
| `CALDOVA_TEST_ID` | `workspace_ids.Test` |
| `CALDOVA_PROD_ID` | `workspace_ids.Production` |
| `CALDOVA_BASE` | Full SHA of the verified, configured `main` |
| `CALDOVA_ENABLED` | `false` during setup |

With Azure CLI already signed into the practice directory, use a clean
checkout of configured `main`. This checks the **current identity** without
syncing or deploying. Repeat under the runner identity in a trusted job
before enabling releases. A human check doesn't prove runner access.

```bash
git switch main
git pull --ff-only
git rev-parse HEAD
python -m pip install -r requirements-release.txt
python scripts/release.py baseline
```

Expect Dev `3`, Test `2`, Production `2` for ongoing recalls. This checks
Dev Git status, stage assignments, pairings, bindings and model queries.
If a workload can't use this identity, stop and record the failing call.
Do not substitute a personal credential in the hosted runner.

### GitHub Actions

Require [Caldova PR](.github/workflows/ci.yml) on `main`. Create environments
`caldova-test` and `caldova-production` restricted to protected `main`.
Require an independent reviewer on production and prevent self-review.
Use a GitHub plan that supports these protections in private repositories.
Configure [OIDC][oidc] for each environment subject and set `AZURE_CLIENT_ID`
and `AZURE_TENANT_ID`. Azure Identity requests fresh GitHub assertions
when needed. The [release workflow](.github/workflows/release.yml)
uses one concurrency group across Test and the Production approval.

### Azure Pipelines

Create a pipeline from [azure-pipelines.yml](azure-pipelines.yml). Use it
as required build validation on the Azure Repos `main` branch. Create an
Azure Resource Manager workload identity service connection named
`caldova-practice` with the runner application and an authorized subscription.
Restrict it to this pipeline and enforce a protected `refs/heads/main`
branch control check on the connection itself. PR builds must not use it.
The Azure CLI task supplies the connection IDs; `AzurePipelinesCredential`
uses the job token to renew assertions only in that task.
On the `caldova-practice` environment add an exclusive lock. Set
`CALDOVA_APPROVERS` to an independent reviewer or group. The lock covers
the release stage, including its server-side manual validation. Ensure
hosted job time limits allow the Spark runs. Restrict who can edit checks,
queue runs and override variables.

### Exercise the selected identity

On configured `main`, choose **Run workflow** in *Caldova practice release*
or **Run pipeline** in Azure Pipelines. A manual run checks the baseline
only, even when releases are enabled. Check all three model results in the
log. This verifies read access, not the ability to deploy or execute jobs.

## 5. Branch out and demonstrate the fix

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

## 6. Decide whether to promote

Both runners run [the same CI](scripts/ci.py). `fabric-cicd` identifies
changed items. Git independently checks the base, changed paths and clean
checkout. Release mode allows exactly the five exercise files and items.
This is not a general dependency resolver. A full deploy is never the
fallback for missing history, a deletion or an unexpected change.

[The shared runner](scripts/release.py) checks Dev against the merge SHA,
updates Dev from Git, and calls [Deploy Stage Content][deploy] with explicit
Dev item IDs. It waits for completion, checks pairing and bindings, then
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
- If Git moved before Dev sync, review the new head. If pairing or scope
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
[binding]: https://learn.microsoft.com/fabric/cicd/deployment-pipelines/understand-the-deployment-process
[rules]: https://learn.microsoft.com/fabric/cicd/deployment-pipelines/create-rules
[git]: https://learn.microsoft.com/fabric/cicd/git-integration/git-automation
[credentials]: https://learn.microsoft.com/rest/api/fabric/core/git/update-my-git-credentials
[deploy]: https://learn.microsoft.com/rest/api/fabric/core/deployment-pipelines/deploy-stage-content
[query]: https://learn.microsoft.com/rest/api/power-bi/datasets/execute-queries-in-group
[oidc]: https://learn.microsoft.com/azure/developer/github/connect-from-azure-openid-connect
[practices]: https://learn.microsoft.com/fabric/cicd/best-practices-cicd

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
