mock_provider "azuread" {
  mock_data "azuread_client_config" {
    defaults = {
      tenant_id = "00000000-0000-0000-0000-000000000000"
      object_id = "00000000-0000-0000-0000-000000000001"
    }
  }
}

mock_provider "fabric" {
  mock_data "fabric_capacity" {
    defaults = { state = "Active" }
  }
  mock_resource "fabric_deployment_pipeline" {
    defaults = { id = "00000000-0000-0000-0000-000000000006" }
  }
}

variables {
  tenant_id   = "00000000-0000-0000-0000-000000000000"
  capacity_id = "00000000-0000-0000-0000-000000000002" # Mock capacity, pii-allow
  dev_git = {
    provider     = "AzureDevOps"
    organization = "example"
    project      = "Practice project"
    repository   = "caldova"
  }
}

run "named_reader_environment" {
  command = apply
  variables {
    capacity_id     = null
    capacity_name   = "practice"
    workspace_names = { Dev = "Shared", Preview = "Isolated Preview", Test = "QA", Production = "Demo" }
    dev_git = {
      provider     = "AzureDevOps"
      organization = "example"
      project      = "Practice project"
      repository   = "caldova"
      branch       = "lab/start"
    }
  }
  override_data {
    target = data.fabric_capacity.practice
    values = { id = "00000000-0000-0000-0000-000000000002", state = "Active" }
  }
  override_resource {
    target = fabric_workspace.practice["Dev"]
    values = { id = "00000000-0000-0000-0000-000000000007" }
  }
  override_resource {
    target = fabric_workspace.practice["Test"]
    values = {
      id       = "00000000-0000-0000-0000-000000000008"
      identity = { service_principal_id = "00000000-0000-0000-0000-000000000013" }
    }
  }
  override_resource {
    target = fabric_workspace.practice["Production"]
    values = {
      id       = "00000000-0000-0000-0000-000000000009"
      identity = { service_principal_id = "00000000-0000-0000-0000-000000000014" }
    }
  }
  override_resource {
    target = fabric_workspace.preview[0]
    values = { id = "00000000-0000-0000-0000-000000000010" }
  }
  override_resource {
    target = azuread_application.runner[0]
    values = { client_id = "00000000-0000-0000-0000-000000000011" }
  }
  override_resource {
    target = azuread_service_principal.runner[0]
    values = { object_id = "00000000-0000-0000-0000-000000000012" }
  }
  assert {
    condition = (
      length(output.workspace_ids) == 4 &&
      output.workspace_ids.Preview == fabric_workspace.preview[0].id &&
      fabric_workspace.preview[0].display_name == "Isolated Preview" &&
      fabric_workspace.preview[0].capacity_id == data.fabric_capacity.practice.id &&
      alltrue([for key, ws in fabric_workspace.practice :
        ws.display_name == var.workspace_names[key] && ws.capacity_id == data.fabric_capacity.practice.id
      ]) &&
      [for s in fabric_deployment_pipeline.practice.stages : s.workspace_id] ==
      [output.workspace_ids.Dev, output.workspace_ids.Test, output.workspace_ids.Production] &&
      !contains(keys(fabric_workspace_role_assignment.runner), "Preview") &&
      length(fabric_workspace_git.dev) == 1 &&
      fabric_workspace_git.dev[0].workspace_id == output.workspace_ids.Dev &&
      fabric_workspace_git.dev[0].git_provider_details.branch_name == "lab/start" &&
      fabric_workspace_git.dev[0].git_provider_details.directory_name == "/workspace"
    )
    error_message = "Import lab/start into Dev only. Keep Preview out of the pipeline and runner grants."
  }
  assert {
    condition = (
      fabric_workspace.practice["Dev"].identity == null &&
      fabric_workspace.preview[0].identity == null &&
      toset(keys(fabric_workspace_role_assignment.model_reader)) == toset(["Production", "Test"]) &&
      fabric_workspace.practice["Test"].identity.service_principal_id != fabric_workspace.practice["Production"].identity.service_principal_id &&
      alltrue([for stage, grant in fabric_workspace_role_assignment.model_reader :
        fabric_workspace.practice[stage].identity.type == "SystemAssigned" &&
        grant.workspace_id == output.workspace_ids[stage] &&
        grant.principal.id == fabric_workspace.practice[stage].identity.service_principal_id &&
        grant.principal.id != output.runner_object_id &&
        grant.principal.type == "ServicePrincipal" && grant.role == "Viewer"
      ])
    )
    error_message = "Give each target's own identity Viewer only in that workspace, independently of the release app."
  }
}

run "duplicate_workspace_names" {
  command = plan
  variables {
    workspace_names = { Dev = "Shared", Preview = "Team Preview", Test = "SHARED", Production = "Demo" }
  }
  expect_failures = [var.workspace_names]
}

run "unrecognized_preview_name" {
  command = plan
  variables {
    workspace_names = { Dev = "Shared", Preview = "Isolated", Test = "QA", Production = "Demo" }
  }
  expect_failures = [var.workspace_names]
}

run "conflicting_capacity_inputs" {
  command = plan
  variables { capacity_name = "other" }
  expect_failures = [data.fabric_capacity.practice]
}

run "github_connection" {
  command = plan
  variables {
    dev_git = {
      provider      = "GitHub"
      owner         = "example"
      repository    = "caldova"
      connection_id = "00000000-0000-0000-0000-000000000005"
    }
  }
  assert {
    condition = (
      fabric_workspace_git.dev[0].git_provider_details.owner_name == var.dev_git.owner &&
      fabric_workspace_git.dev[0].git_provider_details.git_provider_type == "GitHub" &&
      fabric_workspace_git.dev[0].options.allow_override_items &&
      fabric_workspace_git.dev[0].git_credentials.source == "ConfiguredConnection" &&
      fabric_workspace_git.dev[0].git_credentials.connection_id == var.dev_git.connection_id
    )
    error_message = "GitHub requires the operator's configured Fabric connection."
  }
}

run "dev_import" {
  command = apply
  variables {
    runner_object_id = "00000000-0000-0000-0000-000000000003"
  }
  override_resource {
    target = fabric_workspace.practice["Dev"]
    values = { id = "00000000-0000-0000-0000-000000000007" }
  }
  override_resource {
    target = fabric_workspace.practice["Test"]
    values = { id = "00000000-0000-0000-0000-000000000008" }
  }
  override_resource {
    target = fabric_workspace.practice["Production"]
    values = { id = "00000000-0000-0000-0000-000000000009" }
  }
  assert {
    condition = (
      length(fabric_workspace_git.dev) == 1 &&
      fabric_workspace_git.dev[0].workspace_id == fabric_workspace.practice["Dev"].id &&
      fabric_workspace_git.dev[0].initialization_strategy == "PreferRemote" &&
      fabric_workspace_git.dev[0].options.allow_override_items &&
      fabric_workspace_git.dev[0].git_provider_details.branch_name == "dev" &&
      fabric_workspace_git.dev[0].git_provider_details.directory_name == "/workspace" &&
      fabric_workspace_git.dev[0].git_provider_details.project_name == var.dev_git.project &&
      fabric_workspace_git.dev[0].git_credentials.source == "Automatic" &&
      fabric_workspace_git.dev[0].git_credentials.connection_id == null
    )
    error_message = "Only Dev should import dev:/workspace using the Azure Repos operator."
  }
}

run "missing_github_connection" {
  command = plan
  variables {
    dev_git = { provider = "GitHub", owner = "example", repository = "caldova" }
  }

  expect_failures = [var.dev_git]
}

run "missing_azure_project" {
  command = plan
  variables {
    dev_git = { provider = "AzureDevOps", organization = "example", repository = "caldova" }
  }
  expect_failures = [var.dev_git]
}

run "reject_example_organization" {
  command = plan
  variables {
    dev_git = { provider = "AzureDevOps", organization = "<organization-name>", project = "Practice", repository = "caldova" }
  }
  expect_failures = [var.dev_git]
}

run "manual_connection" {
  command = plan
  variables {
    dev_git = null
  }
  assert {
    condition     = length(fabric_workspace_git.dev) == 0 && length(fabric_workspace.practice) == 3 && length(fabric_workspace.preview) == 0
    error_message = "Manual setup must keep all stage workspaces without managing Git."
  }
}

run "dedicated_release_identity" {
  command = plan

  assert {
    condition = (
      length(azuread_application.runner) == 1 &&
      length(azuread_service_principal.runner) == 1 &&
      azuread_application.runner[0].sign_in_audience == "AzureADMyOrg" &&
      azuread_application.runner[0].owners == azuread_service_principal.runner[0].owners &&
      contains(azuread_application.runner[0].owners, data.azuread_client_config.operator[0].object_id)
    )
    error_message = "The operator must own the dedicated application and service principal."
  }

  assert {
    condition = { for stage, grant in fabric_workspace_role_assignment.runner :
      stage => grant.role
    } == { Dev = "Contributor", Test = "Member", Production = "Member" }
    error_message = "Grant Member only where the release updates the existing model."
  }
}

run "externally_managed_identity" {
  command = plan
  variables {
    runner_object_id = "00000000-0000-0000-0000-000000000003"
  }

  assert {
    condition = (
      length(azuread_application.runner) == 0 &&
      length(azuread_service_principal.runner) == 0 &&
      output.runner_client_id == null &&
      output.runner_object_id == var.runner_object_id &&
      alltrue([for grant in fabric_workspace_role_assignment.runner :
        grant.principal.id == var.runner_object_id
      ]) &&
      fabric_deployment_pipeline_role_assignment.runner.principal.id == var.runner_object_id
    )
    error_message = "Use the supplied principal for release grants without registering another release app."
  }
}

run "wrong_directory" {
  command = plan
  variables {
    tenant_id = "00000000-0000-0000-0000-000000000004" # Mock directory, pii-allow
  }
  expect_failures = [azuread_application.runner[0]]
}

run "inactive_capacity" {
  command = plan
  override_data {
    target = data.fabric_capacity.practice
    values = { state = "Inactive" }
  }
  expect_failures = [data.fabric_capacity.practice]
}
