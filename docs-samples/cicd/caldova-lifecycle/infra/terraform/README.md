---
title: Prepare the Caldova practice workspaces
date: 2026-12-23
status: preview
tags: [fabric, terraform, cicd, entra]
---

# Prepare the Caldova practice workspaces

This configuration creates three workspaces on **one existing capacity**
and assigns them to `Caldova Practice Pipeline` in this order:

| Stage | Default workspace |
| --- | --- |
| Dev | Caldova Practice Dev |
| Test | Caldova Practice Test |
| Production | Caldova Practice Production |

By default, Terraform also registers **Caldova Practice Release** in
Microsoft Entra ID and creates its service principal. This is the identity
the hosted release job uses, not your personal sign-in. Use a separate
installation for each practice repository.

The supplied configuration connects only Dev to Git and imports the
initial definitions. Test and Production stay empty. Terraform doesn't
create a capacity or repository, load data, deploy between stages, or
create a client secret.

## Validate locally

From this directory, use Terraform 1.8 or later (below 2.0) and network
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

For Terraform-managed Git, check that you can read the private repository.
The sign-in app needs the delegated `Workspace.GitUpdate.All` scope for
[Update from Git](https://learn.microsoft.com/rest/api/fabric/core/git/update-from-git).
This permission is for the operator's sign-in, not the release identity.

Your account also needs permission to create and own an [app registration][app]
and [service principal][sp]. Use the same operator for subsequent runs:
Terraform sets that account as owner of both objects.

**Inputs:** Copy `terraform.tfvars.example` to `terraform.tfvars`. Set
`tenant_id` to the practice directory ID and `capacity_id` to the Fabric
capacity GUID, not its Azure resource path. Choose a unique `name_prefix`.
Keep variables, plans and state private and out of Git.

If your organization manages the identity separately, set `runner_object_id`
to the dedicated **enterprise application object ID** in that tenant.
Terraform then skips both Entra objects. Get the client ID from the app
owner. Don't switch modes after provisioning: doing so can delete the
Terraform-managed identity or replace its grants.

## Choose how to connect Dev

Choose once, before the first plan. Push the 14 base items to the private
repository first. Verify that `dev` contains `/workspace` and you can read
it. Don't point this configuration at the sample fork.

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
to `dev` at `/workspace` and initializes it with `PreferRemote`. Fabric
imports the definitions from Git. Terraform doesn't sync subsequent commits
or configure the release identity's Git credentials.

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

Check the tenant, active capacity, operator and names. A new installation
only adds resources. For Terraform-managed Git, expect one
`fabric_workspace_git.dev[0]` for Dev. Verify the private repository,
branch, folder and `PreferRemote` before you approve. Only use this
initial import with a new, empty Dev. Stop if the plan replaces or
destroys an existing Git connection. For manual setup,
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
- `workspace_ids` and `stage_ids` map stage names to IDs.
  `deployment_pipeline_id` identifies the pipeline.

### If Git setup fails

Wait for any sync in progress to finish. Check **Workspace settings** >
**Git integration**, **Source control**, and `terraform state list`.
Don't reconnect or repeat an import that already finished.

If Dev is connected but `fabric_workspace_git.dev[0]` is absent from
state, don't reapply the original plan. Verify the repository, branch,
and folder. If they match and there are no local edits or conflicts,
use **Update from Git** only for pending incoming items. Verify the
[initial sync][build], including the `baseline` plan. Set `dev_git = null`
and check a fresh plan proposes no Git changes. From here on, follow
manual cleanup.

If Terraform already tracks the connection, keep `dev_git` unchanged.
If the source is wrong, there are conflicts, or the sync status is
unclear, stop and review the mismatch before making changes.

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

For Azure Pipelines, use the separate [Azure DevOps setup](azure-devops/README.md)
before the first setup merge. Skip it for GitHub Actions.
Return to the private repository root and [build Dev][build].
Keep releases disabled. [Runner setup][runner] covers federation,
tenant settings, connections, and Azure permissions.

## Clean up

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
[workspace-git]: https://registry.terraform.io/providers/microsoft/fabric/1.16.0/docs/resources/workspace_git
[github]: https://learn.microsoft.com/fabric/cicd/git-integration/git-get-started
[runner]: ../../SETUP.md#4-set-up-the-runner-and-check-the-baseline
[auth]: https://registry.terraform.io/providers/microsoft/fabric/1.16.0/docs/guides/auth_app_reg_user
[app]: https://registry.terraform.io/providers/hashicorp/azuread/3.10.0/docs/resources/application
[sp]: https://registry.terraform.io/providers/hashicorp/azuread/3.10.0/docs/resources/service_principal
[roles]: https://learn.microsoft.com/fabric/cicd/deployment-pipelines/understand-the-deployment-process#permissions
[trial]: https://learn.microsoft.com/rest/api/fabric/core/workspaces/assign-to-capacity

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
