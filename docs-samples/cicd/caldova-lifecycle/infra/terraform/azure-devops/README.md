---
title: Prepare the Caldova Azure Pipelines connection and environment
date: 2026-12-29
status: preview
tags: [fabric, terraform, azure-devops]
---

# Prepare the Caldova Azure Pipelines connection and environment

Use this configuration only for Azure Repos. It has its own state, separate
from the [Fabric setup](../README.md). It uses your existing release app
and pipeline. It creates an empty Azure resource group and assigns the
release app **Reader** on that group so Azure CLI can select the subscription.
It doesn't create a capacity, set pipeline variables, or start a release.

## Prepare the inputs

1. Reuse the [PR validation pipeline](../../../SETUP.md#set-up-azure-repos-checks)
   on protected `dev`. Don't enable releases. Use a private practice
   project. Stop if it already has a `caldova-practice` environment or service
   connection, or if the app already has a credential with that name.
2. Sign in to the practice tenant and subscription with Azure CLI.
   Run Terraform with an account that can create and delete a resource
   group in that subscription and assign and remove **Reader** on the group.
   You also need to manage the app's federated credentials, read its service
   principal, and create and administer the
   [Azure DevOps resources](../../../SETUP.md#check-azure-devops-access-before-setup).
   If you use separate accounts, follow the [manual setup](../../../SETUP.md#azure-pipelines)
   instead. Replace `<id>` with the practice subscription ID and run
   `az group exists --name caldova-practice-rg --subscription "<id>"`.
   For a new setup, the result must be `false`. Don't reuse an existing
   group or import it into this exercise.
3. In `infra/terraform/azure-devops`, copy `terraform.tfvars.example` to
   `terraform.tfvars`. Keep that file, plans and state private. Enter:

   - `organization` and `project`: the Azure DevOps organization and project names.
   - `pipeline_id`: run `terraform -chdir=../azure-devops-ci output -raw pipeline_id`
     from this directory. For a manual pipeline, run
     `az pipelines show --name "<pipeline-name>" --detect true -o table`
     from the clone root and use **ID**. Don't use a run ID or the Fabric
     deployment pipeline ID.

4. From the clone root, run `python scripts/release-settings.py` to print
   the remaining five settings. Append `--from-terraform infra/terraform`
   if you applied the Fabric setup there. Review the values and replace the
   corresponding lines in `terraform.tfvars`. For a team-provided app, enter
   the values manually instead:

   - `dev_operator`: the script uses your Azure CLI sign-in. If someone else
     updates Dev from Git and approves Test, use their Azure DevOps sign-in
     instead. This person doesn't approve Production.
   - `runner_tenant_id` and `runner_client_id`: the Fabric setup outputs.
     For an external app, use **Application (client) ID** from the app
     registration's **Overview** page.
   - `subscription_id` and `subscription_name`: the approved Azure
     subscription in the practice tenant, not the Fabric capacity.

The group defaults to Sweden Central. To use another approved region,
add `resource_group_location = "eastus"` to the file, replacing `eastus`
with the Azure region name. This doesn't change the Fabric capacity region.

## Review the resources

From this directory, use Terraform 1.11 or later (below 2.0). For local
validation without signing in or supplying inputs, run only the first
three commands **before** creating `terraform.tfvars`.

```console
terraform init
terraform validate
terraform test
terraform plan -out=ado.tfplan
terraform show ado.tfplan
```

For a new setup, expect `Plan: 10 to add, 0 to change, 0 to destroy.`
Stop if the counts differ. Check the project, app, operator, subscription,
and numeric pipeline ID.

- `caldova-practice-rg` is for this exercise only. Keep it empty. The
  release app's service principal gets **Reader** on this group only.
  This doesn't grant access to Fabric data or other resource groups.
- The service connection uses workload identity federation with the existing
  app. Terraform uses the connection's issuer and subject. Branch control
  requires protected `refs/heads/dev` and rejects unknown protection status.
- The environment requires the Dev operator's approval and an exclusive
  lock. The operator can approve their own Test handoff. The separate
  `Review` job prevents self-approval for Production.
- Each authorization names only the saved pipeline. Never enable open access.

After approval, run `terraform apply ado.tfplan`. It applies the saved plan
without another prompt. Verify the checks and restricted pipeline permissions
on both resources in Azure DevOps. If anything is missing or open to all
pipelines, stop. Return to [Azure Pipelines setup](../../../SETUP.md#azure-pipelines)
and complete **For either Azure Pipelines setup**, including
`CALDOVA_APPROVERS`. Keep releases disabled. The manual baseline
run tests the service connection.

**Earlier versions:** If you already created the connection and environment
and granted Azure access separately, skip this setup. Keep the original
configuration and state. Don't reapply this version or import the group.
Continue with the pipeline variables under
[For either Azure Pipelines setup](../../../SETUP.md#azure-pipelines).

## Clean up

Disable releases and wait for all runs to finish. Check that the practice
group is still empty. If anything was added to it, stop. Use the Terraform
files from your original setup commit and the matching state. In that
directory, review `terraform plan -destroy`. Confirm it targets only
resources you created for this exercise before running `terraform destroy`.

The plan includes the Reader assignment and group only if Terraform
created them. For a manual or earlier setup, remove the separately
created assignment and empty practice group yourself. Return to
[Fabric cleanup](../README.md#clean-up).

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
