terraform {
  required_version = ">= 1.8, < 2.0"
  required_providers {
    azuread = {
      source  = "hashicorp/azuread"
      version = "= 3.10.0"
    }
    azurerm = {
      source  = "hashicorp/azurerm"
      version = "= 4.81.0"
    }
    azuredevops = {
      source  = "microsoft/azuredevops"
      version = "= 1.16.0"
    }
  }
}

variable "organization" {
  type     = string
  nullable = false
  validation {
    condition     = can(regex("^[a-zA-Z0-9][a-zA-Z0-9-]*$", var.organization))
    error_message = "Enter the Azure DevOps organization name, not its URL."
  }
}

variable "project" {
  type     = string
  nullable = false
}

variable "pipeline_id" {
  description = "Numeric definition ID of the existing Caldova Azure Pipeline."
  type        = number
  nullable    = false
  validation {
    condition     = var.pipeline_id > 0 && floor(var.pipeline_id) == var.pipeline_id
    error_message = "Specify one positive integer pipeline ID."
  }
}

variable "dev_operator" {
  description = "Principal name of the existing Azure DevOps user who syncs Dev."
  type        = string
  nullable    = false
  validation {
    condition     = length(trimspace(var.dev_operator)) > 0
    error_message = "Specify the Dev operator's principal name."
  }
}

variable "runner_tenant_id" {
  type     = string
  nullable = false
}

variable "runner_client_id" {
  type     = string
  nullable = false
}

variable "subscription_id" {
  type     = string
  nullable = false
}

variable "subscription_name" {
  type     = string
  nullable = false
}

variable "resource_group_location" {
  description = "Azure region for the empty practice resource group's metadata."
  type        = string
  default     = "swedencentral"
  nullable    = false
}

provider "azuread" {
  tenant_id = var.runner_tenant_id
  use_cli   = true
}

provider "azurerm" {
  tenant_id                       = var.runner_tenant_id
  subscription_id                 = var.subscription_id
  use_cli                         = true
  resource_provider_registrations = "none"
  features {
    resource_group {
      prevent_deletion_if_contains_resources = true
    }
  }
}

provider "azuredevops" {
  org_service_url = "https://dev.azure.com/${var.organization}"
  use_cli         = true
}

data "azuread_application" "runner" {
  client_id = var.runner_client_id
}

data "azuread_service_principal" "runner" {
  client_id = var.runner_client_id
}

# AzureCLI@2 selects a subscription before calling Fabric. Keep its scope empty.
resource "azurerm_resource_group" "practice" {
  name     = "caldova-practice-rg"
  location = var.resource_group_location
}

resource "azurerm_role_assignment" "reader" {
  scope                = azurerm_resource_group.practice.id
  role_definition_name = "Reader"
  principal_id         = data.azuread_service_principal.runner.object_id
  principal_type       = "ServicePrincipal"
}

data "azuredevops_project" "practice" {
  name = var.project
}

data "azuredevops_users" "operator" {
  principal_name = var.dev_operator
  lifecycle {
    postcondition {
      condition     = length(self.users) == 1
      error_message = "The Dev operator must match exactly one existing Azure DevOps user."
    }
  }
}

resource "azuredevops_serviceendpoint_azurerm" "runner" {
  project_id                             = data.azuredevops_project.practice.id
  service_endpoint_name                  = "caldova-practice"
  service_endpoint_authentication_scheme = "WorkloadIdentityFederation"
  azurerm_spn_tenantid                   = var.runner_tenant_id
  azurerm_subscription_id                = var.subscription_id
  azurerm_subscription_name              = var.subscription_name
  credentials {
    serviceprincipalid = data.azuread_application.runner.client_id
  }
}

resource "azuredevops_check_branch_control" "dev" {
  project_id                       = data.azuredevops_project.practice.id
  display_name                     = "Require protected dev"
  target_resource_id               = azuredevops_serviceendpoint_azurerm.runner.id
  target_resource_type             = "endpoint"
  allowed_branches                 = "refs/heads/dev"
  verify_branch_protection         = true
  ignore_unknown_protection_status = false
}

resource "azuread_application_federated_identity_credential" "runner" {
  application_id = data.azuread_application.runner.id
  display_name   = "caldova-practice"
  audiences      = ["api://AzureADTokenExchange"]
  issuer         = azuredevops_serviceendpoint_azurerm.runner.workload_identity_federation_issuer
  subject        = azuredevops_serviceendpoint_azurerm.runner.workload_identity_federation_subject
  depends_on     = [azuredevops_check_branch_control.dev]
}

resource "azuredevops_environment" "practice" {
  project_id = data.azuredevops_project.practice.id
  name       = "caldova-practice"
}

resource "azuredevops_check_approval" "sync" {
  project_id            = data.azuredevops_project.practice.id
  target_resource_id    = azuredevops_environment.practice.id
  target_resource_type  = "environment"
  approvers             = [one(data.azuredevops_users.operator.users).id]
  requester_can_approve = true
  instructions          = "Confirm Dev matches the merge commit and has no pending changes. Approve Test only."
}

resource "azuredevops_check_exclusive_lock" "release" {
  project_id           = data.azuredevops_project.practice.id
  target_resource_id   = azuredevops_environment.practice.id
  target_resource_type = "environment"
}

resource "azuredevops_pipeline_authorization" "practice" {
  for_each = {
    endpoint    = azuredevops_serviceendpoint_azurerm.runner.id
    environment = azuredevops_environment.practice.id
  }
  project_id  = data.azuredevops_project.practice.id
  pipeline_id = var.pipeline_id
  type        = each.key
  resource_id = each.value
  depends_on = [
    azurerm_role_assignment.reader,
    azuread_application_federated_identity_credential.runner,
    azuredevops_check_approval.sync,
    azuredevops_check_exclusive_lock.release
  ]
}
