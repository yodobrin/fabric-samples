---
title: Set up the Caldova sample
date: 2026-12-31
status: preview
tags: [fabric, git, terraform, deployment-pipelines]
---

# Set up the Caldova sample

Sign in to [Microsoft Fabric](https://app.fabric.microsoft.com/home?experience=fabric-developer) with
your Fabric account. Confirm you're in the practice tenant and can create
workspaces on the intended capacity, use Git integration and create a
deployment pipeline. Use only disposable workspaces. The sample replaces
tables and consumes capacity. Keep releases disabled until the rehearsal.

## Pause and resume the tutorial

Pause after a verified result, such as the first Dev report or the
Test-only rehearsal. Wait for local commands to finish. Save your next
step, clone path, branch, commit and any pull request or run link privately.
Cloud resources remain in place. Charges and approval deadlines can continue.

Keep each setup folder with its `terraform.tfstate`, input files and
`.terraform.lock.hcl` until cleanup. Don't commit state, variable values
or saved plans to Git. Paths are relative to the original clone root:

* **Fabric:** `../caldova-infra` for the Azure Repos helper, or
  `infra/terraform` if you applied the configuration there.
* **Azure Pipelines and branch policies:** `infra/terraform/azure-devops-ci`.
* **Release infrastructure:** `infra/terraform/azure-devops`.
* **Git reader and connection:** `infra/terraform/git-reader` and its
  `connection` subfolder each have separate state.

In a new terminal:

1. Open the original clone root. Restore any temporary `PATH` changes
   and environment variables. If you created `.venv`, run
   `source .venv/bin/activate` in Bash or `./.venv/Scripts/Activate.ps1`
   in PowerShell on Windows.
2. Run `git status --short --branch` and, after your first commit,
   `git rev-parse HEAD`. Compare with your notes. Preserve unfinished edits.
3. **Setup owner:** [Check your sign-in and capacity](infra/terraform/README.md#prepare-the-practice-tenant).
   Run `terraform -chdir=<folder> state list` for each configuration you
   already applied. Replace `<folder>` with its path above. For example:

   ```console
   terraform -chdir=infra/terraform/azure-devops-ci state list
   ```

   Expect the pipeline and both branch policies. For Fabric, expect the
   workspaces and deployment pipeline. The list shows local records, not
   live status. Verify the last result in the service before continuing.
4. Resume at the next unfinished step. After the rehearsal, use the
   [release guide](RUNBOOK.md). If you already merged, reopen the run for
   that commit. Don't start another run. In Azure Pipelines, selecting
   **Resume** in **Review** authorizes Production.

**No state yet?** Before the first apply, a `.tfplan` is a proposal, not
state. Keep the inputs and [review a fresh plan](infra/terraform/README.md#review-the-plan-before-you-apply).
Don't rerun `prepare-terraform.py` to recreate an existing folder.

**Apply interrupted or state missing after provisioning?** Stop. Check
for an operation in progress. Compare state with actual resources before
retrying. Don't reuse the plan. If state is missing, ask the setup owner
to restore the matching private backup or reconcile the resources with
Terraform. Don't apply or destroy from a fresh clone.
See [Git setup recovery](infra/terraform/README.md#if-git-setup-fails).

## Fabric setup

Obtain approval for the practice workspaces and a dedicated release
identity. Use the same tenant for Fabric and Azure CLI.

## 1. Create a private practice repository

Use **one** provider per installation. Put the sample's tracked files at
the root of an empty private GitHub or Azure Repos repository on `dev`.
Include `.github`, `.gitignore`, `.platform` files and the MIT license.
Don't copy `.venv`, `.git`, Terraform state or local credentials.
After staging the files, run `git ls-files .github workspace`. Check for
both workflow YAML files, the composite action, and the Fabric `.platform`
files. Push the sample and set `dev` as the default branch. Require
independent pull request review and a passing check:

- **GitHub:** Require the `validate` job in [Caldova PR](.github/workflows/ci.yml).
- **Azure Repos:** Follow the steps below to run checks on pull requests
  without starting a release build when you merge the setup change.

Review workflow and script edits as code.

### Set up Azure Repos checks

[Prepare your tools](#prepare-your-tools) and check the
[project permissions](#check-azure-devops-access-before-setup). Check
**Pipelines** and **Repos** > **Branches** > **...** > **Branch policies**
on `dev`. If the pipeline or policies already exist, use their original
state or the [manual steps](#manual-azure-repos-checks). Terraform plans
don't detect resources outside their state.

For a new installation, sign in with `az login`. Copy
`infra/terraform/azure-devops-ci/terraform.tfvars.example` to
`terraform.tfvars` in the same folder. Fill in `organization`, `project`
and `repository` with names, not URLs. Leave `release` commented out.
Keep the inputs, state and plans private. From the clone root, run:

```console
terraform -chdir=infra/terraform/azure-devops-ci init
terraform -chdir=infra/terraform/azure-devops-ci plan
```

Expect **3 to add**: a pipeline named after the repository, automatic
required build validation and one independent reviewer on `dev`. The
pipeline uses [azure-pipelines.yml](azure-pipelines.yml). It skips the
initial run and excludes all push branches during setup. Pull requests
run through the branch policy. No release connection is needed yet.

Run the following command, review the plan again and enter
`yes` only for the expected changes:

```console
terraform -chdir=infra/terraform/azure-devops-ci apply
```

Save the numeric `pipeline_id` for release setup. This is the Azure
pipeline, not the Fabric deployment pipeline. Check the first active
pull request for **Caldova PR** and a `Validate` run.
Continue with [review responsibilities](#assign-the-review-responsibilities).

### Manual Azure Repos checks

Use this alternative only if your team manages the pipeline outside Terraform.
For an existing pipeline, skip creation and check its settings instead.

1. In **Pipelines** > **Pipelines**, create a pipeline. Select **Azure
   Repos Git** and your repository. If prompted, choose **Existing Azure
   Pipelines YAML file**. If a picker opens, select `dev` and
   `/azure-pipelines.yml`, then **Continue**.
2. When [azure-pipelines.yml](azure-pipelines.yml) opens, select
   **Variables** > **New variable**. Set `CALDOVA_ENABLED` to `false`.
   Leave both checkboxes clear. Select **OK**, then **Save**. Open the
   arrow next to **Run** and select **Save**.
3. Open the saved pipeline and select **Edit**. In the YAML editor, open
   **...** next to **Run**, then **Triggers**. The similarly named view
   on the runs page only lists triggers.
4. Under **Continuous integration**, select your repository. Select
   **Override the YAML continuous integration trigger from here**, then
   **Disable continuous integration**. Open **Save & queue** and select
   **Save**. This pauses push builds, not pull request checks.
5. In **Repos** > **Branches**, hover over `dev` and select **...** >
   **Branch policies**. Require at least one reviewer other than the author.
   Reset approval votes when new changes are pushed.
6. Under **Build Validation**, select **+**. Choose your saved pipeline,
   leave **Path filter** blank, and keep **Automatic** and **Required**.
   Select **Immediately when dev is updated**, then **Save**.

### Assign the review responsibilities

Use existing accounts. The team lead reviews the pull request and its
checks. The Dev operator syncs Dev, checks the Warehouse and deployment
history, and authorizes Test. The analyst needs access to view the Test
report. The project manager needs permission to act on the Production
approval. Both need to read the run and download its artifacts. Neither
needs Fabric deployment pipeline Admin for this review.

Keep the project manager separate from the Dev operator and the person
who merges the change. The merge starts the run. If you don't have an
independent approver, stop before enabling releases.

### Check Azure DevOps access before setup

If you use Azure Repos, being able to clone the repository doesn't mean
you can configure the release. Use an account with the following permissions
for setup. You don't need project-wide admin access to work on the report change.
Use an Azure DevOps organization connected to the same Microsoft Entra tenant
as your practice capacity.

| Task | Access to check |
|---|---|
| Create a private repo, if needed | **Create repository** |
| Protect `dev` and require build validation | **Edit policies** on the repo |
| Create the YAML pipeline | **Create build pipeline** |
| Set pipeline variables | **Edit build pipeline** |
| Run the manual baseline | **Queue builds** and an available agent |
| Create an environment or service connection | **Creator** for that resource type |
| Restrict access and configure checks | **Administrator** on each resource |
| Add the Git reader | Assign Basic access and create a project group |
| Restrict the reader | Manage project and repository permissions |

See [repository policies][policies], [pipeline permissions][permissions]
and [approvals and checks][checks]. The service connection and environment
are separate resources even though both use the name `caldova-practice`.
The YAML doesn't create the connection or configure these checks.
For the Azure Pipelines release setup, use an account that can manage
the release app's federated credentials and read its service principal.
In the practice subscription, the account must be able to create and
delete the resource group and assign and remove **Reader** on that group.
Azure DevOps project administration doesn't grant these permissions.
The Git reader setup also requires permission to register an app, add an
expiring secret to that app, and create and share a Fabric cloud connection.
Confirm that your organization allows this and has a Basic license available.
An extra license can incur charges. Don't grant these setup rights to the runner.

With setup complete, a developer needs repository read access, permission
to create and push a branch, contribute to pull requests and view builds.

### Prepare your tools

Work from your private checkout on `dev`. Use Git 2.30 or later, Python
3.11, Terraform 1.11 or later (below 2.0) and Azure CLI. If `python`
doesn't start Python 3.11, use `python3` or `python3.11` in Bash or `py -3.11` in
PowerShell 7.2 or later. The hosted jobs install the test dependencies.

### Provision the workspaces

Before you plan, confirm that the practice group can use Fabric Git
integration and deployment plans. For GitHub, check that the tenant
also allows syncing with GitHub repositories.

Follow [Terraform setup](infra/terraform/README.md), starting with local
validation. For Azure Repos, run `python scripts/prepare-terraform.py`
from the clone root and use `../caldova-infra` for Terraform. For GitHub,
use the variables example in `infra/terraform`. Review four workspaces on your
existing capacity, a deployment pipeline and a dedicated release identity.
Check that Test and Production each get their own workspace identity
with Viewer access in that workspace only.
Keep Preview outside the pipeline and empty until branch-out. Name it
`<prefix> Preview`, for example, `Caldova Practice Preview`. The source
notebook checks the suffix. The person branching out needs permission
to run notebooks, read the Warehouse, and update and refresh the model.
The example also requests an initial Git sync. Approve that connection
only when the same plan creates Dev. Verify the import before continuing.
After approved provisioning, check the assignments and save the Terraform
outputs privately. Return to the private repository root.

Keep Test and Production empty until you verify the original Dev report.

## 2. Build Dev as the original team would

### Import the base items once

**Terraform:** Don't connect or import again. In **Workspace settings** >
**Git integration**, verify your private repository, branch `dev`, and
folder `/workspace`. If the import failed, follow the
[Git recovery steps](infra/terraform/README.md#if-git-setup-fails).

**Manual (`dev_git = null`):** As the workspace admin, open **Workspace
settings** > **Git integration** in empty Dev. Select **Azure DevOps** or
**GitHub**, your private repo, branch `dev`, and folder `/workspace`.
Select **Connect and sync**. Import **from Git** without running a plan.

For both paths, leave Test and Production disconnected from Git.

1. Check the 15 folders in
   `workspace/` against the items in Dev. Include the `baseline` plan, but
   don't count the SQL analytics endpoints Fabric creates for the lakehouses.
   The report, model, and full plan are still in `templates/presentation/`.
2. Reopen Dev and select **Source control** > **Refresh**. Check that the
   last synced commit matches the tip of `dev`, **Changes** and **Updates**
   are empty, and `Caldova_Gold` shows **Synced**. Don't rely on the
   initial status. If the Warehouse shows **Uncommitted**, follow the
   [Warehouse checks](#if-the-warehouse-is-uncommitted-after-import).
3. Open `VL_Caldova` and select **Focus on Active**. In a new workspace,
   expect **Default** to be active. Check that `ingest_window_start` is
   `2024-10-01`. The `dev` value set uses the same date.

### If the Warehouse is uncommitted after import

If Dev is clean, go to the [schema check](#check-the-warehouse-before-loading-data).
Otherwise, check the project file as well as the table SQL. The
[release runner][runner] stops on any pending change, even if the commits match.

This sample intentionally omits `publishprofile.xml` and its project
reference. Don't add them or remove [deployment settings][profile] from
an existing project. A clean sync doesn't establish which data-loss or
table rebuild protections apply during deployment.

1. In **Source control** > **Changes**, select **Review changes**. Select
   `Caldova_Gold` and compare **Last sync vs. workspace**.
2. Compare the [project][project], [table][table] and [item identity][identity]
   on your branch with the same sample revision you imported. Stop if the
   revision differs or you find custom rules. Don't commit or undo a change
   just to clear the status.
3. Refresh **Source control**. If the difference persists, stop and
   [contact Fabric support][support] through your organization. Include the synced
   commit ID, the comparison, and whether you can open **Settings** >
   **Deployment rules** in the Warehouse. **Deployment scripts** is a
   different setting.

**Resume** only when the workspace matches its branch and **Changes** and
**Updates** are empty. In Dev, continue with the schema check. In a feature
workspace, return to the runbook. Until then, don't start another job,
merge changes, or run a release.

### Check the Warehouse before loading data

Open `Caldova_Gold` in Dev. When the SQL endpoint is ready, run this query:

```sql
SELECT COLUMN_NAME, DATA_TYPE, CHARACTER_MAXIMUM_LENGTH, IS_NULLABLE
FROM INFORMATION_SCHEMA.COLUMNS
WHERE TABLE_SCHEMA = 'dbo' AND TABLE_NAME = 'monthly_recall_summary'
ORDER BY ORDINAL_POSITION;
```

Compare all eight columns with the [table definition][table]. The last is
`aged_recall_count BIGINT NULL`. If they match, skip `NB_Bootstrap_Warehouse`.
Run it once only if you can read the schema, Git is clean and the table
is absent. Check again. The notebook can add a missing column, but don't
use it to hide a mismatched import. Stop if the schema differs or the
query fails. A capacity error doesn't mean the table is missing.

Don't start the data pipeline yet. Its last activity refreshes the model
you add next.

### Add the model, report, and full plan

1. From the clean private clone on `dev`, create a setup branch:

   ```console
   git switch -c setup/presentation
   ```

   Use the directory where you applied Terraform for this repository.
   For the Azure Repos helper (`../caldova-infra`), run:

   ```console
   python scripts/configure-presentation.py --from-terraform
   ```

   If you applied Terraform in `infra/terraform`, run this **instead**:

   ```console
   python scripts/configure-presentation.py --from-terraform infra/terraform
   ```

   The script reads the applied Dev workspace ID and checks your Azure CLI
   tenant. It uses your account to [list Warehouses](https://learn.microsoft.com/rest/api/fabric/warehouse/items/list-warehouses)
   and [get the SQL endpoint](https://learn.microsoft.com/rest/api/fabric/warehouse/items/get-warehouse)
   for `Caldova_Gold`. It fills in the local model's `DatabaseQuery`
   expression. It doesn't run SQL, change Fabric, or stage files.
   If discovery fails, check the original Terraform directory, sign-in,
   Warehouse read access, and Git sync. Don't reapply Terraform.

2. Check the generated files:

   ```console
   python scripts/validate-package.py --configured
   git status --short
   ```

   Stop if validation fails or you see anything except the three folders
   below. Otherwise, stage them and review the file list before committing:

   ```console
   git add workspace
   git diff --cached --stat
   ```

   Check for `Caldova_Recall_Model.SemanticModel`,
   `Caldova_Drug_Recall_Overview.Report`, and
   `bronze-silver-gold-semantic.DeploymentPlan`. If the list matches, run:

   ```console
   git commit -m "Bind the recall model to the Dev Warehouse"
   git push -u origin setup/presentation
   ```

3. Open a pull request to `dev`. In the validation log, find
   `Changed workspace items:`. Expect the three folders you just staged,
   not the items from the later report exercise. After independent
   approval and successful checks, squash merge it. Run `git fetch origin`,
   `git switch dev`, then `git merge --ff-only origin/dev`. Save the full
   commit ID from `git rev-parse HEAD` as the initial anchor. In Dev,
   select **Source control** > **Updates** > **Update all**. Verify all 18
   [sample items](sample-manifest.json) and no pending changes.
4. From the clone root, check that the live report uses the Dev model
   and that the model's SQL host and database match Dev's Warehouse:

   ```console
   python scripts/verify-report.py Dev
   ```

   If you applied Terraform inside the clone, append
   `--from-terraform infra/terraform`. Use your setup account. Power BI
   requires model write permission to read the data sources. Expect
   `PASS: Dev report uses Caldova_Recall_Model and local Caldova_Gold.`
   If the check fails, stop and review the workspace and connection.
   [The verifier](README.md#python-command-guide) doesn't test SQL access.
   Use the default single sign-on connection for your own check in Dev.
5. Run `PL_Orchestrate_Recall_Medallion` with the defaults, then
   `NB_Validate_Environment` in `gate` mode with `EXPECTED_STATE` set to
   `baseline`. Expect just `PASS`. Failures include diagnostics. For
   automation, `RETURN_REPORT=True` returns JSON on success. `REPORT_SINK`
   optionally saves a report for either outcome. Open
   `Caldova_Drug_Recall_Overview`. Expect four total and three ongoing recalls. On the
   **Recall Overview** page, clear all filters and verify **Ongoing 90+ Days**
   shows **1**. A blank or missing card means you don't have the starting
   point for this exercise.

The pipeline passes the active library values to Bronze, runs Silver and
Gold, then refreshes the local model once. Standalone Bronze post-actions
use Dev defaults. Do not substitute a plan run for the pipeline in Test.

Keep Preview empty. Give the setup owner the Dev commit, report link,
workspace and deployment pipeline IDs. Finish the release path before
the developer starts the fix.

## 3. Seed Test and Production once

Confirm Dev still matches
the commit you saved. Your personal sign-in can work even if the release
app can't query the Dev model.

1. In Dev, open **Settings** for `Caldova_Recall_Model`. Under **Data access**,
   select **Gateway and cloud connections**.
2. Under **Cloud connections**, map `SqlServer` to a fixed-identity connection
   for the Dev Warehouse. For this exercise, create `Caldova Gold Dev` with
   **OAuth 2.0** and single sign-on (SSO) off. Keep the supplied server and
   database. Use an account authorized to read `dbo.monthly_recall_summary`
   on behalf of everyone who can query the model.
3. Select **Apply**. Reopen the settings and confirm **Maps to** shows
   `Caldova Gold Dev` instead of **Default: Single Sign-On**. Recheck the
   Dev report and the [query limitations][query].

Use the deployment pipeline in Fabric, **not** separate Git imports.
Complete Dev to Test before repeating from Test to practice Production.

1. Deploy the baseline definitions, including the data pipelines, library,
   notebooks, storage, model and report. Verify pairings in the comparison
   view. Do not pair by matching names alone. The two plans are for setup
   and branch-out, not prerequisites for a stage deployment.
2. Select `test` or `prod` in the target `VL_Caldova`. Both start on
   November 1. Check the pipeline's notebook targets in step 4 before
   running it.
3. Direct Lake on SQL [doesn't automatically switch sources][binding].
   In the target stage's [deployment rules][rules], add a data source rule
   for the semantic model. Map its SQL server and database to the target
   Warehouse hostname and item ID. To get both values from the clone root,
   run `python scripts/verify-report.py Test --rule-values` for Test or
   `python scripts/verify-report.py Production --rule-values` for Production.
   Append `--from-terraform infra/terraform` for an in-clone setup.
   Redeploy the model to apply the rule.
   From the clone root, run the command for your current target:

   **Test:**

   ```sh
   python scripts/verify-report.py Test
   ```

   **Production:**

   ```sh
   python scripts/verify-report.py Production
   ```

   For an in-clone setup, append `--from-terraform infra/terraform`.
   Wait for `PASS` for the target. This checks routing, not credentials.
4. In **Workspace settings** > **Workspace identity**, check for **Active**
   and **Viewer**. For an older sample, [upgrade the original setup](infra/terraform/README.md#upgrade-an-existing-practice-installation).
   As the model owner with Contributor or higher, open `Caldova_Recall_Model`
   in that workspace. From **File**, open the model settings. Select
   **Data access** > **Gateway and cloud connections**. Under **Cloud
   connections**, find `SqlServer` and select **Maps to** > **Create a connection**.
   Name it `Caldova Gold Test` in Test or `Caldova Gold Production` in
   Production. Keep **Cloud**, **SQL Server**, the prefilled server and
   database ID, **Encrypted** and **Organizational**. Choose
   [Workspace identity](https://learn.microsoft.com/power-bi/connect-data/service-connect-cloud-data-sources#create-a-shareable-cloud-connection-using-workspace-identity).
   Leave SSO off. Select **Create**, select the new connection in **Maps to**,
   then select **Apply**. Reopen the settings and confirm the mapping.
   Don't use personal credentials or the release app for these connections.

   From the clone root, check the saved mapping and the notebook targets
   in `PL_Orchestrate_Recall_Medallion` for the current stage.
   Use the exact connection name you chose. If you applied Terraform in
   the clone, append `--from-terraform infra/terraform`.

   **Test:**

   ```sh
   python scripts/verify-report.py Test --pipeline --connection "Caldova Gold Test"
   ```

   **Production:**

   ```sh
   python scripts/verify-report.py Production --pipeline --connection "Caldova Gold Production"
   ```

   Expect `PASS` for routing, all four active notebook targets, and the
   mapping with Workspace identity and SSO off. The script reads the
   deployed pipeline definition, which requires read and write permissions.
   It doesn't run the pipeline. On a notebook mismatch, stop. In the
   target pipeline, select the named activity and check **Settings** for
   the workspace and notebook. Resolve the mismatch and rerun the check.

   If you see `Automatic`, select the existing connection in
   **Maps to**, select **Apply**, and run the check again. Don't create a
   duplicate. The next step tests whether the model can read the data.
5. Repeat the [schema check](#check-the-warehouse-before-loading-data) in
   the target Warehouse. Run `NB_Bootstrap_Warehouse` only for a missing
   table. Then run `PL_Orchestrate_Recall_Medallion` and
   confirm the model refresh succeeds. Run `NB_Validate_Environment`
   with `EXPECTED_STATE = "baseline"`.
   Check five Bronze rows, three accepted, one rejected, two Gold groups,
   three total recalls, two ongoing and zero aged. Repeat the load: no counts should
   change. Save the validator output and an unfiltered report screenshot.

## 4. Set up the runner and check the baseline

Use the release app from Terraform, not the operator's account. Configure
federation for **only the provider you chose** below. Don't create a client
secret for the release app. If you supplied an existing service principal,
use its application (client) ID instead of the `runner_client_id` output.

Terraform assigns Fabric roles, but doesn't change tenant settings. As
a **Fabric administrator**, check that tenant settings allow the release
service principal to use Fabric public APIs,
deployment pipelines and Power BI [Execute Queries][query]. Use
`runner_object_id` to identify the enterprise application, not for sign-in.
Verify execution rights, model Read and Build, connection access, OneLake
and Warehouse access. The runner must be able to deploy the selected item
types. Check the identity used by notebook activities, not just the caller.

After configuring federation, [give the release app Git access in Dev](#give-the-release-app-git-access-in-dev).
Pull request validation doesn't use the app.

Run the settings commands from the clone root before rehearsal.
They read the Fabric workspace and deployment pipeline IDs and verify
that `HEAD` and `origin/dev` match the current `dev` on `origin`.
Compare the printed base with your saved starting commit.
Keep the output private. The commands don't save files or start a run.

If `dev` advanced before rehearsal, keep releases disabled. Fetch `origin`
and reconcile the intervening commits with the repository owner. Check
all stages and repeat the hosted baseline at the agreed setup commit.
After rehearsal, never reset `CALDOVA_BASE` to bypass a failed check.

### GitHub Actions

Create environments
`caldova-test` and `caldova-production` restricted to protected `dev`.
Set the Dev operator as a required reviewer on `caldova-test`. This pauses
the Test job for the operator to sync Dev. The manual baseline job uses
the same environment, so it also needs operator approval.
Require the project manager as reviewer on `caldova-production` and prevent
self-review. Don't include the Dev operator among production reviewers.
Use a GitHub plan that supports these protections in private repositories.
Use an account that can manage the app's federated credentials to
configure [OIDC][oidc] for each environment subject.
Set `AZURE_CLIENT_ID` to `runner_client_id` and `AZURE_TENANT_ID` to
`runner_tenant_id`. Run the following command and save each `NAME=value`
pair as an Actions repository variable. Keep `CALDOVA_ENABLED=false`.

```console
python scripts/release-settings.py --pipeline --from-terraform infra/terraform
```

Azure Identity requests fresh GitHub assertions
when needed. The [release workflow](.github/workflows/release.yml)
uses one concurrency group across Test and the Production approval.

### Azure Pipelines

Use the pipeline you created for build validation. After you enable
releases, a merge into `dev` that changes `workspace/` triggers it.
Azure Pipelines can check the
environment and service connection before it evaluates stage conditions,
even with `CALDOVA_ENABLED=false`.

Use the [Azure DevOps Terraform configuration](infra/terraform/azure-devops/README.md)
to prepare both resources and their checks. It also creates an empty
Azure resource group, `caldova-practice-rg`, and grants the release app
**Reader** on that group only. Skip to **For either Azure Pipelines setup**
after applying the plan. Don't provision these resources twice.
If `caldova-practice` already exists, check ownership, the client ID
against `runner_client_id`, and the pipeline permissions.
Don't reuse another app's connection or overwrite its checks.

**Manual alternative:** Follow the
[workload identity setup][ado-federation] for an Azure Resource
Manager service connection named `caldova-practice`. Use an authorized
subscription, `runner_tenant_id` and `runner_client_id`. Don't let Azure
DevOps register another app. Add a federated credential
to the release app using the draft connection's issuer and subject.

Restrict it to this pipeline and enforce a protected `refs/heads/dev`
branch control check on the connection itself. PR builds must not use it.
The Azure CLI task supplies the connection IDs; `AzurePipelinesCredential`
uses the job token to renew assertions only in that task.
Create a separate **environment** named `caldova-practice`. Authorize this
pipeline to use it. Add an approval check for the
Dev operator and an exclusive lock. The approval pauses the `Release`
stage before Test. The manual `Baseline` stage doesn't use this environment.
The lock covers the release stage, including its manual validation.

For manual setup only, use the Azure permissions listed under
[Check Azure DevOps access before setup](#check-azure-devops-access-before-setup).
Create a dedicated empty resource group
and [assign Reader](https://learn.microsoft.com/azure/role-based-access-control/role-assignments-portal)
to the release service principal on that group only. Keep it empty.

**For either Azure Pipelines setup:** Keep releases disabled. If you used
`infra/terraform` for Fabric, append `--from-terraform infra/terraform`
to the Python command. For a pipeline managed outside Terraform, go to
[Set variables in Azure DevOps](#set-variables-in-azure-devops).

#### Update the pipeline with Terraform

```console
python scripts/release-settings.py --release-block
```

Check the Azure pipeline ID and enter the independent Production
approver's account or group. In `infra/terraform/azure-devops-ci/terraform.tfvars`,
replace the commented `release` block with the printed block. Keep
`enabled = false` and use the original CI state. Run:

```console
terraform -chdir=infra/terraform/azure-devops-ci apply
```

Enter `yes` only for an in-place update to the existing pipeline variables:
**0 to add, 1 to change, 0 to destroy**. Continue to
[Check the release settings](#check-the-release-settings).

#### Set variables in Azure DevOps

```console
python scripts/release-settings.py --pipeline
```

Open the pipeline under **Pipelines** > **Pipelines** > **Edit** >
**Variables**. Add or update each printed `NAME=value` pair using the
separate name and value fields. Set `CALDOVA_APPROVERS` to the independent
Production approver's account or group. Keep `CALDOVA_ENABLED=false`.
Leave queue-time overrides off and save without queuing.
Don't add the Fabric Git connection ID here. Enter it as a run parameter
when you [give the release app Git access in Dev](#give-the-release-app-git-access-in-dev).

Don't apply `azure-devops-ci` to adopt a pipeline. The release connection
uses its numeric ID but doesn't add it to the CI state. A separate migration
requires importing the [pipeline definition](https://registry.terraform.io/providers/microsoft/azuredevops/1.16.0/docs/resources/build_definition#import)
and any existing [build validation](https://registry.terraform.io/providers/microsoft/azuredevops/1.16.0/docs/resources/branch_policy_build_validation#import)
and [reviewer policies](https://registry.terraform.io/providers/microsoft/azuredevops/1.16.0/docs/resources/branch_policy_min_reviewers#import)
and reviewing the plan for changes to variables, triggers, and policies.
If Terraform already manages them, recover the original state instead.

#### Check the release settings

The Azure CLI task selects the subscription before it calls Fabric.
The manual baseline run tests sign-in. If it fails, check the tenant,
subscription and group-scoped Reader assignment. Don't grant
subscription-wide write access.

Use the project manager's existing
Azure DevOps account or an authorized group. Exclude the Dev operator,
the person who merges, and the person who starts the run. Don't allow
queue-time overrides. The
`Review` job uses [manual validation][validation] for Production, not the
Dev operator's environment check. Confirm the pipeline has enough hosted
job time for Spark and restrict who can edit the pipeline and its checks.

Keep the push trigger override until the manual baseline succeeds.

### Give the release app Git access in Dev

Dev is already connected to Git. The operator updates Dev. The release
app only reads [Git status][status]. The operator's sign-in, a successful
build and an Azure Pipelines service connection test don't give the app
Git access. Keep `CALDOVA_ENABLED=false`.

#### Azure Repos

Use this setup for both manually created and Terraform-managed pipelines.
The release app signs in through federation. A separate Git reader supplies
the [Azure DevOps source control connection][ado-git]. It doesn't need a
Fabric role, an Azure subscription role or permission to push changes.
Your sign-in provisions the resources. The pipeline doesn't use your sign-in.

Decide who assigns Basic access. By default, Terraform uses the operator's
organization **Add Users** permission (`express` means Basic). Project
administration alone isn't enough. If an organization administrator will
assign Basic instead, follow the handoff in step 2.

1. At the clone root, run the following commands as the setup operator.
   Use a private Python 3.11 virtual environment for the dependencies.
   Append `--from-terraform infra/terraform` to the second command only
   if you applied the Fabric setup there.

   ```console
   python -m pip install -r requirements-release.txt
   python scripts/prepare-terraform.py --git-reader
   ```

2. Open `infra/terraform/git-reader/terraform.tfvars.json`. Check the
   organization, project and repository against `origin`, and the tenant
   and `runner_object_id` against the Fabric outputs. Keep the file private.
   Don't reuse this folder for a different repository.

   ```console
   terraform -chdir=infra/terraform/git-reader init
   ```

   **If an administrator assigns Basic:** Follow [Administrator handoff](#administrator-handoff)
   before applying. Otherwise, continue with the default setup.

   ```console
   terraform -chdir=infra/terraform/git-reader apply
   ```

   By default, expect a new app, service principal and Basic entitlement.
   After an administrator handoff, expect none of those. Both paths add
   a dedicated group, project visibility and **Read** on this repository
   only. Stop on changes or deletions. If **Add Users** fails with 5032,
   keep the state and use the handoff. Don't start over.

3. Create the Fabric connection and grant the release app **User** on it.
   Work on a trusted machine without Terraform tracing or shared logs.

   ```console
   terraform -chdir=infra/terraform/git-reader/connection init
   python scripts/git-reader.py create
   ```

   Check the repository URL and release service principal. Expect only
   the Fabric connection and role assignment. Type `create` to confirm.
   The helper requests a seven-day secret on the reader app from Microsoft
   Graph. It uses that same credential to check that the reader can
   read this repository, then supplies it to Terraform as an ephemeral
   input for the write-only connection field. Let the helper finish
   retrying while the new permissions take effect.
   Record the **Secret ID** and expiry for rotation. Use the separate
   **Fabric Git connection ID** in Azure Pipelines.
   If setup stops, see [Recovery and rotation](#recovery-and-rotation).

4. Open the practice pipeline in Azure Pipelines and select **Run pipeline**.
   Set **Pipeline version** to `dev` first. Under **Parameters**, in
   **Fabric Git connection ID (leave none for baseline)**,
   enter the connection ID from the helper. Select **Run**. `ConfigureGit`
   checks the repository, selects the connection for the federated release
   app in Dev and reads back its Git credentials. It doesn't reconnect Dev,
   sync or deploy. An unexpected existing selection stops the job.
   Fabric saves the selection for the app. On the next run, leave `none`
   to select `Baseline` without clearing that selection.

   **Expected result:** `Git reader verified for the release app. No deployment requested.`
   A skipped job isn't a pass. Continue to [Exercise the selected identity](#exercise-the-selected-identity).

#### Administrator handoff

Use the original reader directory and state. If setup already started, run
`terraform -chdir=infra/terraform/git-reader state list`. If it lists
`azuredevops_service_principal_entitlement.reader` with or without an index,
Terraform owns access. Don't switch modes or remove the entitlement.

1. If the reader app and service principal don't exist yet, create just
   those resources for the handoff. Skip this command if both are in state.
   Stop if only one exists or the plan replaces anything.

   ```console
   terraform -chdir=infra/terraform/git-reader apply "-target=azuread_service_principal.reader"
   ```

2. Run `terraform -chdir=infra/terraform/git-reader state show azuread_application.reader`.
   Give the administrator the exact `display_name` and `client_id`.
   In **Organization settings** > **Users**, the administrator adds that
   reader with **Basic**, without selecting a project. If it's already
   listed, verify Basic instead of adding it again. If you added it to
   **Contributors** or **Readers**, remove only that membership under
   **Project settings** > **Permissions** > the group > **Members**.
   Keep the organization entry. The Terraform lookup can't verify the license.
3. In `infra/terraform/git-reader`, create `reader.auto.tfvars` containing
   `admin_managed_access = true`. Keep this local file with the original
   state through cleanup. Return to [Azure Repos](#azure-repos) step 2
   and run the full apply. Don't repeat the targeted command.

#### Recovery and rotation

Keep releases disabled. Don't retry while an earlier operation might still
be running. In Fabric, open **Settings** > **Manage connections and gateways**
and find the connection named for this reader. In Microsoft Entra, open
**App registrations** > the reader app > **Certificates & secrets**.
Compare the `Caldova Git reader v<number>` label and secret ID to the helper
output. Check what Terraform saved:

```console
terraform -chdir=infra/terraform/git-reader/connection state list
```

* **No Fabric apply started:** Wait for the reader to appear in Azure
  DevOps. Check its Basic access, group membership and repository **Read**
  grant. If the helper reports a repository ID mismatch, stop and check
  whether somebody replaced the repository. Don't retry against a new ID.
  For a failed rotation before apply, remove only the newly issued,
  unused key by ID before retrying `rotate`. Keep the working key.
* **Creation failed before Fabric received the credential:** Only if you
  confirm there's no connection in Fabric or state and the request has
  finished, remove the unused secret by ID from the reader app and retry
  `create`. If the result is uncertain, stop. Don't delete a possible live key.
* **Only the grant failed:** If `fabric_connection.git` is in state and
  matches the connection in Fabric, but the release app lacks **User**,
  run `python scripts/git-reader.py repair`. Confirm the plan adds only
  `fabric_connection_role_assignment.runner`. This doesn't request a key.
* **Both resources exist:** Get the ID with
  `terraform -chdir=infra/terraform/git-reader/connection output -raw connection_id`.
  Repeat `ConfigureGit` with that ID. If the connection exists only in
  Fabric or the IDs differ, stop and reconcile the original state with
  the connection owner. Don't create another connection.
* **The release app has a different connection selected:** `ConfigureGit`
  won't replace it. Keep the original connection and use `rotate` to
  renew it. Don't destroy and recreate it. If the original was deleted,
  stop. The sample can't repair a stale selection. The release owner
  must reconcile the app's [Git credentials][credentials] before continuing.

Before expiry, disable releases and wait for active runs to finish. Run
`python scripts/git-reader.py rotate`. Expect an update to the same
connection, not a replacement. If a prior rotation stopped after requesting
a key, the helper asks you to type `recover` to use a new version and keep
existing keys. Type `rotate` only after reviewing the plan.
Run `ConfigureGit` again with the returned ID. Before the first release,
repeat the baseline too. Verify the new credential works before retiring
the previous secret by its ID in Entra. In **Certificates & secrets**,
match the previous ID, not the latest one, and delete only the superseded
reader secret. The helper doesn't revoke keys.
If verification fails, leave releases disabled and keep the previous key.

To clean up, run `python scripts/git-reader.py destroy`. Confirm only the
reader connection and its grant are removed. Then review
`terraform -chdir=infra/terraform/git-reader destroy` before confirming.
Terraform removes the app, credentials, group and grants. If an administrator
assigned Basic, record the reader name before cleanup and have that administrator
remove its organization entry afterward. Otherwise Terraform removes it.
Don't remove the operator's Git connection or the release app here.

#### GitHub

The sample doesn't include a GitHub setup job. Continue only if your team
already has a reviewed way to run the following requests as the release app.

1. **Connection owner:** In Fabric, open **Settings** > **Manage connections
   and gateways** > **Connections**. Find or create a [Git provider
   connection][git] for the same private GitHub repository as Dev. Confirm that
   the identity stored in the connection can read the repository.
2. Select **Manage users** for that connection. Share it with the release
   service principal as [User][share]. Use `runner_object_id` to identify
   the app. Save the Fabric connection ID for the next step. Never put
   credentials in YAML, variables or Terraform state.
3. **Release engineer:** Use the app's federated identity in an approved
   setup job, not your personal sign-in. The Git APIs below require at
   least **Contributor** in Dev. As the app, [get the connection][connection]
   and confirm it matches Dev's repository. If you can't read it, stop
   and check **Manage users** on the connection.
4. As the app, call [Update My Git Credentials][credentials] once for Dev.
   Use `PATCH /v1/workspaces/{devWorkspaceId}/git/myGitCredentials` with
   the following body. Replace the placeholder with the Fabric connection
   ID. `Automatic` doesn't work for service principals. This step selects
   the connection for this caller only. Don't reconnect or initialize Dev.

   ```json
   {
     "source": "ConfiguredConnection",
     "connectionId": "<fabric-connection-id>"
   }
   ```

**Verify without deploying.** Use the same app for both reads. The
manual baseline checks for a configured connection with a nonempty ID.
It doesn't select the connection or compare the ID with the owner's ID.

1. [Get My Git Credentials][get-credentials] (`GET` on the same path)
   must return `ConfiguredConnection` and the expected connection ID.
   If the hosted check says the runner needs a configured Git connection,
   it stopped before reading Git status. Check which app and workspace
   you used for setup.
2. Call [Get Status][status] for Dev when no update is running. For HTTP
   `202`, wait for the operation to succeed and retrieve its result.
   A status result confirms read access. If the call fails, check repository
   access and use the Fabric error code and request ID when available.
3. `remoteCommitHash` must match the run's `dev` commit and `changes` must
   be empty. A setup commit outside `/workspace` can leave `workspaceHead`
   at an earlier commit with nothing to update in Fabric. During Git setup
   and baseline checks, the runner verifies that the earlier commit is an
   ancestor and both `/workspace` trees are identical. If it can't, check
   the Git history and workspace differences. Don't discard workspace edits.
   Promotion still requires both commit IDs to match the reviewed change.

### Exercise the selected identity

On configured `dev`, choose **Run workflow** in *Caldova practice release*
or **Run pipeline** in Azure Pipelines. For Azure Pipelines leave the
Git connection ID at `none` to run the read-only baseline. Check all
three model results in the log. This checks Git status, stage assignments,
pairings, bindings and model queries, not the ability to deploy or
execute jobs. Stop if the
runner can't read Git status. Don't substitute a personal credential.
If the Dev model query returns HTTP 401 after Git verification, check
the [Dev cloud connection](#3-seed-test-and-production-once) and the
release app's model permissions before repeating the baseline.

**Ready to rehearse:** Manually compare the logged results with the
reports. The baseline tests access, not correctness. Dev should show three
ongoing recalls and one aged recall. Test and Production should each show
two ongoing and zero aged. Keep the successful run and its `verified-`
artifact. The Test job reads the previous run's artifacts through Actions
read access or the Azure Pipelines build identity's **View builds** access.
Don't expire or remove that evidence between releases.

## 5. Rehearse through Test

1. **DevOps engineer:** Confirm the hosted baseline, `CALDOVA_BASE` and
   `origin/dev` identify the same commit. From a clean clone, run
   `git fetch origin` and `git switch -c setup/rehearsal origin/dev`.
   In `workspace/NB_Gold_Publish.Notebook/notebook-content.py`, insert
   just the comment shown immediately below the existing parameter:

   ```python
   run_mode = "full"
   # Verify the release path.
   ```

   In `tests/solution.json`, change only `"target": "production"` to
   `"target": "test"`. Don't change the expected counts.

   ```console
   git add workspace/NB_Gold_Publish.Notebook/notebook-content.py tests/solution.json
   git --no-pager diff --cached
   git commit -m "Rehearse the release through Test"
   git push -u origin setup/rehearsal
   ```

2. Open a pull request to `dev`. Have the reviewer confirm both edits and
   the passing checks. Enable releases only now:
   * **Terraform-managed Azure pipeline:** In the `release` block of
     `infra/terraform/azure-devops-ci/terraform.tfvars`, set `enabled = true`.
     Run `terraform -chdir=infra/terraform/azure-devops-ci apply`. Confirm
     only an in-place pipeline update. This restores the YAML push trigger.
   * **Manual Azure pipeline:** In the YAML editor, select **...** next
     to **Run** > **Triggers** > **Continuous integration**. Select the
     repository, clear the YAML trigger override and save without queuing.
     Set `CALDOVA_ENABLED` to `true` under **Variables**.
   * **GitHub Actions:** Set the repository variable `CALDOVA_ENABLED` to `true`.
3. Squash merge into unchanged `dev`. Find the push run. Check `release.json`
   for the merge ID, the anchor as parent, `target: test`, and only
   `NB_Gold_Publish.Notebook`. Don't merge another change yet.
4. **Dev operator:** While Test waits for approval, select **Update all**
   in Dev. Confirm the comment is present, the merged commit is synced
   and no changes remain. Run `PL_Orchestrate_Recall_Medallion`. Refresh
   the unfiltered report visuals. Expect **3 ongoing and 1 aged**.
   Approve only Test in the matching run, not a manual baseline.
5. **Analyst:** Compare `test-receipt.json` with the refreshed Test report:
   **2 ongoing and 0 aged**. Confirm the notebook comment in Test, no
   Production approval or deployment, and unchanged Production cards.
   If anything differs, stop. Check connections and job history before
   retrying. The rehearsal doesn't exercise Production approval or jobs.
6. **DevOps engineer:** Hand the successful run, new `dev` commit and
   workspace links to the [developer](RUNBOOK.md). Keep the anchor fixed,
   releases enabled and Preview empty.

**If the rehearsal fails:** Hold the developer handoff. Save the first error
and check the deployment history. If no deployment started, repair the
connection or permission and retry the failed job on the same commit.
Check the exact comment in Dev before approval and in Test after deployment.
If Fabric doesn't preserve it, or a partial deployment leaves the result
uncertain, don't merge a second rehearsal or move `CALDOVA_BASE`. Stop,
retain the evidence and follow the [recovery instructions](RUNBOOK.md#failure-evidence-and-cleanup).

[table]: workspace/Caldova_Gold.Warehouse/dbo/Tables/monthly_recall_summary.sql
[project]: workspace/Caldova_Gold.Warehouse/Caldova_Gold.sqlproj
[identity]: workspace/Caldova_Gold.Warehouse/.platform
[runner]: scripts/release.py
[profile]: https://learn.microsoft.com/fabric/data-warehouse/deployment-configurations
[support]: https://learn.microsoft.com/power-bi/support/create-support-ticket#create-a-support-ticket
[binding]: https://learn.microsoft.com/fabric/cicd/deployment-pipelines/understand-the-deployment-process
[rules]: https://learn.microsoft.com/fabric/cicd/deployment-pipelines/create-rules
[git]: https://learn.microsoft.com/fabric/cicd/git-integration/git-automation
[ado-git]: https://learn.microsoft.com/fabric/cicd/git-integration/automate-git-integration-with-service-principal#connect-an-existing-workspace-to-use-service-principal
[share]: https://learn.microsoft.com/rest/api/fabric/core/connections/add-connection-role-assignment
[connection]: https://learn.microsoft.com/rest/api/fabric/core/connections/get-connection
[credentials]: https://learn.microsoft.com/rest/api/fabric/core/git/update-my-git-credentials
[get-credentials]: https://learn.microsoft.com/rest/api/fabric/core/git/get-my-git-credentials
[status]: https://learn.microsoft.com/rest/api/fabric/core/git/get-status
[query]: https://learn.microsoft.com/rest/api/power-bi/datasets/execute-queries-in-group
[oidc]: https://learn.microsoft.com/azure/developer/github/connect-from-azure-openid-connect
[ado-federation]: https://learn.microsoft.com/azure/devops/pipelines/release/configure-workload-identity?view=azure-devops
[policies]: https://learn.microsoft.com/azure/devops/repos/git/branch-policies?view=azure-devops
[permissions]: https://learn.microsoft.com/azure/devops/pipelines/policies/permissions?view=azure-devops
[checks]: https://learn.microsoft.com/azure/devops/pipelines/process/approvals?view=azure-devops
[validation]: https://learn.microsoft.com/azure/devops/pipelines/tasks/reference/manual-validation-v1

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
