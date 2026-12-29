---
title: Prepare the Caldova Azure Pipelines connection and environment
date: 2026-12-29
status: preview
tags: [fabric, terraform, azure-devops]
---

# Prepare the Caldova Azure Pipelines connection and environment

Use this configuration only for Azure Repos. It has its own state, separate
from the [Fabric setup](../README.md). It uses your existing release app
and pipeline. It doesn't create users, grant Azure roles, set pipeline
variables, or start a release. The provider tests use mocks, not a live project.

## Prepare the inputs

1. Reuse the [PR validation pipeline](../../../SETUP.md#set-up-azure-repos-checks)
   on protected `dev`. Don't enable releases. Use a private practice
   project. Stop if it already has a `caldova-practice` environment or service
   connection, or if the app already has a credential with that name.
2. Sign in with Azure CLI in the practice tenant. Use an account that can
   manage the app's federated credentials and create and administer the
   [Azure DevOps resources](../../../SETUP.md#check-azure-devops-access-before-setup).
   If different people manage these resources, use the manual setup instead.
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
     For an external app, ask its owner for the client ID.
   - `subscription_id` and `subscription_name`: the approved Azure
     subscription in the practice tenant, not the Fabric capacity.

## Review the resources

From this directory, use Terraform 1.8 or later (below 2.0). For local
validation without signing in or supplying inputs, run only the first
three commands **before** creating `terraform.tfvars`.

```console
terraform init
terraform validate
terraform test
terraform plan -out=ado.tfplan
terraform show ado.tfplan
```

For a new setup, expect `Plan: 8 to add, 0 to change, 0 to destroy.`
Check the project, app, operator,
subscription, and numeric pipeline ID. Review both resources named
`caldova-practice`:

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
and complete **For either Azure Pipelines setup**, including Azure read
access and `CALDOVA_APPROVERS`. Keep releases disabled. The manual baseline
run tests the service connection.

## Clean up

Disable releases and wait for all runs to finish. From this directory,
review `terraform plan -destroy`. Confirm it targets only this configuration's
resources before running `terraform destroy`. Remove any separate Azure grants
and return to [Fabric cleanup](../README.md#clean-up).

---
> 🤖 *Co-edited with AI (GitHub Copilot CLI)*
