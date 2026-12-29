mock_provider "azuread" {
  mock_data "azuread_application" {
    defaults = { id = "/applications/00000000-0000-0000-0000-000000000001" }
  }
  mock_data "azuread_service_principal" {
    defaults = { object_id = "00000000-0000-0000-0000-000000000008" }
  }
}

mock_provider "azurerm" {
  mock_resource "azurerm_resource_group" {
    defaults = { id = "/subscriptions/00000000-0000-0000-0000-000000000007/resourceGroups/caldova-practice-rg" } # Mock scope, pii-allow
  }
}

mock_provider "azuredevops" {
  mock_data "azuredevops_project" {
    defaults = { id = "00000000-0000-0000-0000-000000000002" }
  }
  mock_data "azuredevops_users" {
    defaults = { users = [{ id = "00000000-0000-0000-0000-000000000003" }] }
  }
  mock_resource "azuredevops_environment" {
    defaults = { id = "42" }
  }
  mock_resource "azuredevops_serviceendpoint_azurerm" {
    defaults = {
      id                                   = "00000000-0000-0000-0000-000000000004"
      workload_identity_federation_issuer  = "https://issuer.example.invalid"
      workload_identity_federation_subject = "sc://practice/project/caldova-practice"
    }
  }
}

variables {
  organization      = "practice"
  project           = "project"
  pipeline_id       = 123
  dev_operator      = "operator"
  runner_tenant_id  = "00000000-0000-0000-0000-000000000005" # Mock directory, pii-allow
  runner_client_id  = "00000000-0000-0000-0000-000000000006"
  subscription_id   = "00000000-0000-0000-0000-000000000007" # Mock subscription, pii-allow
  subscription_name = "practice"
}

run "protected_release" {
  command = apply
  assert {
    condition = (
      data.azuread_service_principal.runner.client_id == var.runner_client_id &&
      azurerm_role_assignment.reader.principal_id == data.azuread_service_principal.runner.object_id &&
      azurerm_role_assignment.reader.principal_type == "ServicePrincipal" &&
      azurerm_role_assignment.reader.scope == azurerm_resource_group.practice.id &&
      azurerm_role_assignment.reader.role_definition_name == "Reader"
    )
    error_message = "Limit Azure Reader to the release service principal on the dedicated practice group."
  }
  assert {
    condition = (
      azuredevops_serviceendpoint_azurerm.runner.credentials[0].serviceprincipalid == var.runner_client_id &&
      azuread_application_federated_identity_credential.runner.issuer == "https://issuer.example.invalid" &&
      azuread_application_federated_identity_credential.runner.subject == "sc://practice/project/caldova-practice"
    )
    error_message = "Federate the existing release app with this connection's issuer and subject."
  }
  assert {
    condition = (
      azuredevops_check_branch_control.dev.target_resource_id == azuredevops_serviceendpoint_azurerm.runner.id &&
      azuredevops_check_branch_control.dev.allowed_branches == "refs/heads/dev" &&
      azuredevops_check_branch_control.dev.verify_branch_protection &&
      !azuredevops_check_branch_control.dev.ignore_unknown_protection_status &&
      azuredevops_check_approval.sync.target_resource_id == azuredevops_environment.practice.id &&
      one(azuredevops_check_approval.sync.approvers) == "00000000-0000-0000-0000-000000000003" &&
      azuredevops_check_exclusive_lock.release.target_resource_id == azuredevops_environment.practice.id
    )
    error_message = "Protect the connection itself and require the Dev operator and lock on the environment."
  }
  assert {
    condition = (
      azuredevops_pipeline_authorization.practice["endpoint"].resource_id == azuredevops_serviceendpoint_azurerm.runner.id &&
      azuredevops_pipeline_authorization.practice["environment"].resource_id == azuredevops_environment.practice.id &&
      alltrue([for key, permission in azuredevops_pipeline_authorization.practice :
        permission.pipeline_id == var.pipeline_id && permission.type == key
      ])
    )
    error_message = "Authorize only the selected pipeline for both resources."
  }
}

run "no_all_pipeline_access" {
  command = plan
  variables {
    pipeline_id = 0
  }
  expect_failures = [var.pipeline_id]
}

run "unknown_operator" {
  command = plan
  override_data {
    target = data.azuredevops_users.operator
    values = { users = [] }
  }
  expect_failures = [data.azuredevops_users.operator]
}
