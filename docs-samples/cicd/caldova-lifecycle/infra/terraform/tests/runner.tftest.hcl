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
    condition     = length(fabric_workspace_git.dev) == 0 && length(fabric_workspace.practice) == 3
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
    error_message = "Use the supplied principal for every grant without creating another identity."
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
