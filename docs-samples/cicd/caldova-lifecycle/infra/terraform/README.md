---
title: Prepare the Caldova practice workspaces
date: 2026-12-29
status: preview
tags: [fabric, terraform, cicd, entra]
---

# Prepare the Caldova practice workspaces

The named setup creates four workspaces on **one existing capacity**.
It assigns three of them to `Caldova Practice Pipeline` in this order:

| Stage | Default workspace |
| --- | --- |
| Dev | Caldova Practice Dev |
| Test | Caldova Practice Test |
| Production | Caldova Practice Production |

**Preview** stays empty, outside the pipeline and without release app
access. For this exercise, use a name ending in ` Preview` so the
plan's source notebook recognizes it. Select it when you branch out. Don't
create workspaces in the portal before running Terraform.

By default, Terraform also registers **Caldova Practice Release** in
Microsoft Entra ID and creates its service principal. This is the identity
the hosted release job uses, not your personal sign-in. Use a separate
installation for each practice repository.

Terraform provisions a separate [workspace identity][wi] on Test and
Production in the same apply. It grants each identity **Viewer** only
in its own workspace. This [allows SQL reads][sql-roles] across that
workspace, not just the summary table. Use dedicated practice workspaces.
In a shared workspace, prefer [Warehouse and table permissions][sql-grants].
The model uses this identity only after you configure its cloud connection
in [the target setup](../../SETUP.md#3-seed-test-and-production-once).

The example asks Terraform to connect only Dev to Git and start the
initial import. Test and Production stay empty. Terraform doesn't
create a capacity or repository, load data, deploy between stages, or
create a client secret.

## Validate locally

From this directory, use Terraform 1.11 or later (below 2.0) and network
access to download `microsoft/fabric` 1.16.0 and `hashicorp/azuread` 3.10.0.
These checks use mock providers for the tests. You don't need to sign in
or create a variables file.

```sh
terraform fmt -check
terraform init -backend=false
terraform validate
terraform test
```

## Prepare the practice tenant

**Operator:** Run Terraform as the Dev operator. Use
[Azure CLI user authentication][auth] in the practice tenant.
You need a Fabric license, permission to create workspaces and deployment
pipelines, and permission to list and assign the active Fabric capacity.
Prefer a provisioned capacity. Fabric supports [trial assignment][trial],
but confirm eligibility, quota and expiry before relying on a trial.
This Terraform setup hasn't been proven on a trial. Fabric grants the
creator Admin access to the workspaces and pipeline.

Before planning, check that your tenant allows your group to use Git
integration and, for GitHub, to sync with GitHub repositories. Verify
that you can read the private repository and use the selected connection.
For Terraform-managed Git, the operator's sign-in app needs these
delegated Fabric permissions:

- `Workspace.ReadWrite.All` to [connect][connect] and [initialize][initialize].
- `Workspace.GitUpdate.All` to [update from Git][update]. The example
  permissions in the Azure CLI guide aren't a complete list for this sample.

If you use the provider's [user app registration][auth], open that
registration in Microsoft Entra ID. Under **API permissions**, select
**Add a permission** > **Power BI Service** > **Delegated permissions**.
Add the missing scopes and get consent as required by your tenant. Follow
the guide to expose the API, authorize Azure CLI, and sign in to the
practice tenant with the registration's application ID URI and `/.default`.
If your organization manages this sign-in, ask the owner to verify the
scopes. Don't grant them to **Caldova Practice Release**. If you can use
Git in the Fabric portal but not through the API, choose manual setup
before applying.

Your account also needs permission to create and own an [app registration][app]
and [service principal][sp]. Use the same operator for subsequent runs:
Terraform sets that account as owner of both objects.

## Name your workspaces

**Azure Repos, new installation:** From the root of your clean private
clone, after pushing the sample, run:

```sh
python scripts/prepare-terraform.py
```

The helper reads your Azure CLI tenant and HTTPS `origin` on `dev.azure.com`.
Check the displayed tenant, repository and branch (`dev`). Enter
the existing capacity name and a unique prefix. Press Enter to accept
each suggested workspace name or type another name. The prefix also
names the pipeline and release app.

The helper creates `../caldova-infra` beside the clone, not in Git.
It writes the configuration, provider lock and `terraform.tfvars.json`,
not cloud resources. Use **that directory** for all Terraform commands
including recovery and cleanup. Don't run the helper again or apply a
second configuration. Continue at [Review the plan](#review-the-plan-before-you-apply).

**GitHub or custom inputs:** Instead, work in `infra/terraform`. Copy
`terraform.tfvars.example` to `terraform.tfvars`. Set `tenant_id` to the
practice directory ID, `capacity_name` to the existing capacity name,
`name_prefix` to a unique prefix and `workspace_names` to four unique
names. For ID lookup, replace `capacity_name` with `capacity_id` (the
Fabric capacity GUID, not its Azure resource path). Keep variables,
plans and state private and out of Git.

**Existing installations:** Keep your original inputs and state. Omitting
`workspace_names` retains the three stage workspaces and prefix-based
names. Don't change the branch, add Preview or switch directories as
part of an existing deployment.

If your organization manages the identity separately, set `runner_object_id`
to the dedicated **enterprise application object ID** in that tenant.
Terraform then skips both Entra objects. Get the client ID from the app
owner. Don't switch modes after provisioning: doing so can delete the
Terraform-managed identity or replace its grants.

## Choose how to connect Dev

Choose once, before the first plan. Push the 15 base items to the private
repository first. Verify that `dev` contains `/workspace` and you can read it.
Don't point this configuration at the sample fork.

**Terraform (default in the example):** In `terraform.tfvars`, fill in `dev_git` from
the example for Azure Repos. Use names, not URLs. Fabric uses your Azure
DevOps credentials. To use an existing Fabric Git connection instead,
add its `connection_id` to the block.

For GitHub, replace the entire block with the following. Use the ID of
an existing [Fabric GitHub connection][github] you can use for the private
repository. Don't enter a token or the release app's client ID.

```hcl
dev_git = {
  provider      = "GitHub"
  owner         = "<user-or-organization>"
  repository    = "<repository-name>"
  connection_id = "<fabric-connection-guid>"
}
```

On creation, [the provider][workspace-git] connects the new Dev workspace
to the selected branch at `/workspace` and initializes it with `PreferRemote`. For an
empty Dev and a populated branch, the expected action is **Update from Git**.
The example sets `allow_override_items = true` to accept incoming items.
It doesn't check whether Dev is empty. Only approve this for a new Dev.

The provider requests an ordinary sync, not a deployment plan run.
The [API][update] requires `beta=true` to pass a plan for execution.
[Provider 1.16.0][provider-source] doesn't request that option. This
doesn't establish whether the initial sync imports the `baseline` plan
definition. Verify it with the other items before proceeding. Terraform
doesn't sync subsequent commits or configure the release identity's Git
credentials.

**Manual:** Replace the entire `dev_git` block with `dev_git = null`.
Terraform still provisions the workspaces, pipeline, roles and optional
identity. After provisioning, [connect Dev in Fabric][build]. Use `null`
also if you already connected Dev manually with an earlier sample.
Older variables files that omit `dev_git` keep their manual connection.
Don't switch a managed connection to `null` after applying: Terraform
would disconnect it. Changing the repository can replace the connection.

## Review the plan before you apply

```sh
terraform init
terraform plan -out=practice.tfplan
terraform show practice.tfplan
```

Check the tenant, active capacity, operator and names. The new Azure Repos
setup adds 14 resources, with no changes or deletions. Expect four new
workspaces, one pipeline, the release app and service principal, six
role assignments and one Dev Git connection. Check `SystemAssigned`
on Test and Production only. The identities are part of the workspaces.
The two `model_reader` assignments grant each identity Viewer in its
own stage, separate from the release grants below.

For Terraform-managed Git, expect one
`fabric_workspace_git.dev[0]` for Dev. Verify the private repository,
branch, folder, `PreferRemote` and `allow_override_items = true`.
Approve the Git resource only if the same plan creates Dev. If Dev
already exists, don't add, replace or remove its connection. Changing
`options` forces replacement. For manual setup,
expect no Git resource. Both paths include the workspaces and pipeline
above, the two Entra objects unless you supplied an identity, and these
four assignments to the service principal:

| Scope | Role | Purpose |
|---|---|---|
| Dev | Contributor | Deploy from the source workspace |
| Test | Member | Update the existing semantic model |
| Production | Member | Update the existing semantic model |
| Deployment pipeline | Admin | Run stage deployments |

Check your [semantic model permissions][roles]. If tenant policy restricts
updates to the model owner, Member alone isn't enough. A successful plan
doesn't prove you can create resources or that the job can deploy.

Only after approval, run `terraform apply practice.tfplan`. This applies
the saved plan **without another prompt**. Verify the assignments in Fabric
and check `terraform output`:

- `runner_client_id` and `runner_tenant_id` identify the app and directory
  for federation. The client ID output is absent for an existing identity.
- `runner_object_id` identifies the enterprise application for Fabric access.
- `workspace_ids` includes Preview for the named setup. `stage_ids`
  includes only Dev, Test and Production.
  `deployment_pipeline_id` identifies the pipeline.

In Test and Production, check **Workspace settings** > **Workspace
identity** for **Active** and **Viewer**. Don't remove a configured
identity from Terraform. That deprovisions it and breaks its connections.

### Upgrade an existing practice installation

If you used the previous sample without workspace identities, keep your
original Terraform directory, state, inputs and lock file. Don't run
`prepare-terraform.py` again. Back up `main.tf` outside the configuration
directory. Compare it with this version and bring in only `model_stages`,
the workspace `identity` argument and the `model_reader` role assignment.
From the original directory, run:

```sh
terraform plan -out=identities.tfplan
terraform show identities.tfplan
```

Expect only Test and Production to update **in place** and one new
Viewer assignment per target. Stop on any replacement, deletion, Git
change or other difference. If the plan matches and you approve it, run:

```sh
terraform apply identities.tfplan
```

Check both workspace identities before setting up the model connections.
If a connection name is already in use, keep the old connection and give
the new one a distinct name, such as `Caldova Gold Test WI`. Select
the new name in **Maps to**. Verify refresh and the report before the
owner retires an old connection. Check that no other items depend on it.

### If Git setup fails

Wait for any sync in progress to finish. Check **Workspace settings** >
**Git integration**, **Source control**, and `terraform state list`.
Don't reuse the saved plan. A failed apply can leave Dev connected even
if Terraform didn't save the connection in state.

- **Dev wasn't created.** Check the operator permissions and repository
  settings. Review a fresh plan against the checks above before retrying.
- **Dev exists but isn't connected.** If the Git resource is absent
  from state and Dev is empty, set `dev_git = null` and review a fresh
  plan for no Git changes. Use manual setup. Otherwise stop and reconcile
  the workspace and state before continuing.
- **Dev is connected but `fabric_workspace_git.dev[0]` isn't in state.**
  Don't reconnect. This provider version doesn't support `terraform import`
  for the connection. Confirm the private repository, the selected branch, and
  `/workspace` folder. Set `dev_git = null` and verify a new plan proposes
  no Git changes. Keep this connection manual through cleanup.
- **Dev is connected and Terraform tracks it.** Keep `dev_git` unchanged.
  If the connection isn't initialized, the provider can drop it from
  state on refresh. Stop on a state warning or any proposed Git change.

If the connection is wrong or initialization failed, don't sync.
Check Fabric and the current state again. If the connection is no longer
in state, treat it as unmanaged. Only for a new, empty practice Dev with
no pending operation and no managed connection, have the workspace admin
confirm it's safe to disconnect in **Git integration**. After disconnecting,
set `dev_git = null`, verify a fresh plan shows no Git changes, then use
manual setup. Otherwise, have the workspace admin reconcile the source
and state before any further changes.

For a correctly initialized connection, refresh **Source control**.
If only expected
incoming items remain, use **Update from Git** once, without running a plan.
If the sync already finished, don't import again. [Verify the initial
sync][build]: all 15 sample items, including `baseline`, the correct commit,
and no pending changes. If the source is wrong, the connection isn't
initialized, or there are conflicts or unexpected edits, stop. Don't
overwrite items to force a clean sync.

### If a role assignment fails with `PrincipalNotFound`

Terraform can create the workspaces and pipeline before Fabric recognizes
the new service principal. Don't start over or reuse the original plan.

1. Check the tenant and enterprise application's object ID in Microsoft
   Entra ID. Compare `terraform state list` with the resources and role
   assignments in Fabric. If they disagree, reconcile them before you retry.
2. Allow time for replication. In the same directory, with the same state
   and inputs, run `terraform plan -out=remaining.tfplan`.
3. Review `terraform show remaining.tfplan`. If it lists only the missing
   approved assignments, run `terraform apply remaining.tfplan`. Stop for
   any other change. Verify the roles and run `terraform plan` again.
   Expect no changes.

## Verify the Dev import

Return to the private repository root and [build Dev][build].
Keep releases disabled. After feature review, [runner setup][runner]
covers federation, tenant settings, connections and Azure permissions.

## Clean up

Use the original state directory. Save changes and disconnect the Preview
branch in Fabric if you connected it during branch-out. Let Terraform
remove the Preview workspace it created. Don't remove it manually.
Disable releases and wait for all runs to finish. If you used the
[Azure DevOps configuration](azure-devops/README.md#clean-up), destroy
its resources first. Remove any manually configured service connection or
federated credentials. If you connected Dev manually, disconnect it in
Fabric. Otherwise let Terraform disconnect it during destroy. Keep the
operator's Git connection available until then. Review the output of
`terraform plan -destroy` before `terraform destroy`. This removes the
workspaces and their contents, the pipeline, grants and any identity
created by this configuration.
It leaves an externally managed identity, the capacity and repository intact.

[build]: ../../SETUP.md#2-build-dev-as-the-original-team-would
[wi]: https://learn.microsoft.com/fabric/security/workspace-identity
[sql-roles]: https://learn.microsoft.com/fabric/data-warehouse/workspace-roles
[sql-grants]: https://learn.microsoft.com/fabric/data-warehouse/sql-granular-permissions
[workspace-git]: https://registry.terraform.io/providers/microsoft/fabric/1.16.0/docs/resources/workspace_git
[provider-source]: https://github.com/microsoft/terraform-provider-fabric/blob/v1.16.0/internal/services/workspacegit/resource_workspace_git.go
[connect]: https://learn.microsoft.com/rest/api/fabric/core/git/connect
[initialize]: https://learn.microsoft.com/rest/api/fabric/core/git/initialize-connection
[update]: https://learn.microsoft.com/rest/api/fabric/core/git/update-from-git
[github]: https://learn.microsoft.com/fabric/cicd/git-integration/git-get-started
[runner]: ../../SETUP.md#4-set-up-the-runner-and-check-the-baseline
[auth]: https://registry.terraform.io/providers/microsoft/fabric/1.16.0/docs/guides/auth_app_reg_user
[app]: https://registry.terraform.io/providers/hashicorp/azuread/3.10.0/docs/resources/application
[sp]: https://registry.terraform.io/providers/hashicorp/azuread/3.10.0/docs/resources/service_principal
[roles]: https://learn.microsoft.com/fabric/cicd/deployment-pipelines/understand-the-deployment-process#permissions
[trial]: https://learn.microsoft.com/rest/api/fabric/core/workspaces/assign-to-capacity

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
