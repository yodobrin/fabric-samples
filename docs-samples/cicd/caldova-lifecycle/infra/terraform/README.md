---
title: Prepare the Caldova practice workspaces
date: 2026-12-20
status: preview
tags: [fabric, terraform, cicd]
---

# Prepare the Caldova practice workspaces

This configuration creates three empty workspaces on **one existing capacity**
and assigns them to `Caldova Practice Pipeline` in this order:

| Stage | Default workspace |
| --- | --- |
| Dev | Caldova Practice Dev |
| Test | Caldova Practice Test |
| Production | Caldova Practice Production |

All three are disposable practice environments. Terraform doesn't create
a capacity, connect Git, import items, or deploy content.

## Validate locally

From this directory, use Terraform 1.8 or later (below 2.0) and network
access to download `microsoft/fabric` 1.16.0. These checks don't require a
Fabric login or a variables file.

```sh
terraform fmt -check
terraform init -backend=false
terraform validate
```

## Provision later in an authorized practice tenant

**Operator:** Run Terraform as the human who will connect Dev. Configure the
provider's [Azure CLI user authentication][auth] for the correct tenant.
You need a Fabric license, permission to create workspaces and deployment
pipelines, and permission to list and assign the active Fabric capacity.
Prefer a provisioned capacity. Fabric supports [trial assignment][trial],
but confirm eligibility, quota and expiry before relying on a trial.
This Terraform setup hasn't been proven on a trial. Fabric grants the
creator Admin access to the workspaces and pipeline.

**Runner:** Supply a separate Microsoft Entra service principal in the same
tenant. Use its enterprise application **object ID**, not the application
(client) ID. Allow it to call Fabric public APIs in tenant settings. Terraform
grants Contributor in all three workspaces and Admin on this pipeline, the
only pipeline role. These grants don't configure Git or model connections.

**Inputs:** Copy `terraform.tfvars.example` to `terraform.tfvars`. Replace
`capacity_id` with the Fabric capacity GUID and `runner_object_id` with the
runner object ID. Set a unique `name_prefix` for your installation. Keep
credentials out of Terraform and keep variables, plans and state private.

When authorized, run `terraform init` and review `terraform plan`. A fresh
installation should add eight resources, with no changes or deletions.
Only then run `terraform apply` and review the confirmation. Check
`terraform output`: `workspace_ids` and `stage_ids` map stage names to IDs;
`deployment_pipeline_id` identifies the pipeline. Verify each assignment
and both identities' access in Fabric.

## Connect only Dev to Git

1. Enable Fabric Git integration for the operator and chosen provider.
   Copy the [sample](../../README.md) contents to the root of a private
   Azure Repos or GitHub repository. The operator needs repository access
   and `main` must contain `/workspace` with the base definitions.
2. In **Dev**, open **Workspace settings > Git integration**. Choose
   **Azure DevOps** (Azure Repos) or **GitHub**, authorize in Fabric, and
   select the repository, branch `main`, and folder `/workspace`.
3. Select **Connect and sync**. Import from Git into Dev, not the reverse.
   Verify the base items, then return to
   [Build Dev](../../SETUP.md#2-build-dev-as-the-original-team-would).
   Leave **Test** and **Production** disconnected from Git.

For cleanup, disconnect Git in Dev first. Review `terraform plan -destroy`
before `terraform destroy`. Deleting the workspaces removes their contents,
including items added outside Terraform. The existing capacity and repository
are not managed here.

[auth]: https://registry.terraform.io/providers/microsoft/fabric/1.16.0/docs/guides/auth_app_reg_user
[trial]: https://learn.microsoft.com/rest/api/fabric/core/workspaces/assign-to-capacity

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
