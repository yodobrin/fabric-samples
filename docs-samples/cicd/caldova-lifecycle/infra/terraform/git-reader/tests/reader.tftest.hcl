mock_provider "azuread" {
  mock_data "azuread_client_config" {
    defaults = {
      tenant_id = "00000000-0000-0000-0000-000000000000"
      object_id = "00000000-0000-0000-0000-000000000001"
    }
  }
  mock_resource "azuread_application" {
    defaults = {
      object_id = "00000000-0000-0000-0000-000000000002"
      client_id = "00000000-0000-0000-0000-000000000003"
    }
  }
  mock_resource "azuread_service_principal" {
    defaults = { object_id = "00000000-0000-0000-0000-000000000004" }
  }
}

mock_provider "azuredevops" {
  mock_data "azuredevops_service_principal" {
    defaults = { descriptor = "aadsp.practice-reader" }
  }
  mock_data "azuredevops_project" {
    defaults = { id = "00000000-0000-0000-0000-000000000005" }
  }
  mock_data "azuredevops_git_repository" {
    defaults = { id = "00000000-0000-0000-0000-000000000006" }
  }
}

variables {
  admin_managed_access = false
  tenant_id            = "00000000-0000-0000-0000-000000000000"
  runner_object_id     = "00000000-0000-0000-0000-000000000007"
  organization         = "practice"
  project              = "Practice project"
  repository           = "Recall lab"
}

run "only_reader_gets_scoped_access" {
  command = apply
  assert {
    condition = (
      azuredevops_service_principal_entitlement.reader[0].origin_id == azuread_service_principal.reader.object_id &&
      azuredevops_service_principal_entitlement.reader[0].origin_id != var.runner_object_id &&
      azuredevops_service_principal_entitlement.reader[0].account_license_type == "express" &&
      one(azuredevops_group.reader.members) == azuredevops_service_principal_entitlement.reader[0].descriptor &&
      azuredevops_git_permissions.read_sample.repository_id == data.azuredevops_git_repository.practice.id &&
      azuredevops_git_permissions.read_sample.permissions == tomap({ GenericRead = "Allow" }) &&
      azuredevops_project_permissions.view_project.permissions == tomap({ GENERIC_READ = "Allow" }) &&
      output.reader.url == "https://dev.azure.com/practice/Practice%20project/_git/Recall%20lab/" &&
      output.reader.application_id == azuread_application.reader.object_id
    )
    error_message = "Only grant project visibility and sample repository Read to the Git reader."
  }
}

run "administrator_registered_reader" {
  command = apply
  variables {
    admin_managed_access = true
  }
  assert {
    condition = (
      length(azuredevops_service_principal_entitlement.reader) == 0 &&
      data.azuredevops_service_principal.reader[0].origin_id == azuread_service_principal.reader.object_id &&
      one(azuredevops_group.reader.members) == "aadsp.practice-reader" &&
      azuredevops_git_permissions.read_sample.repository_id == data.azuredevops_git_repository.practice.id &&
      azuredevops_git_permissions.read_sample.permissions == tomap({ GenericRead = "Allow" })
    )
    error_message = "Reuse the registered reader without managing its organization access."
  }
}

run "wrong_directory" {
  command = plan
  variables {
    tenant_id = "00000000-0000-0000-0000-000000000008" # Mock directory, pii-allow
  }
  expect_failures = [azuread_application.reader]
}
