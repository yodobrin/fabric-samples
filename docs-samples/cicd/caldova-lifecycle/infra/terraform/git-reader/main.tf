terraform {
  required_version = ">= 1.11, < 2.0"
  required_providers {
    azuread = {
      source  = "hashicorp/azuread"
      version = "= 3.10.0"
    }
    azuredevops = {
      source  = "microsoft/azuredevops"
      version = "= 1.16.0"
    }
  }
}

variable "organization" {
  type = string
  validation {
    condition     = can(regex("^[a-zA-Z0-9][a-zA-Z0-9-]*$", var.organization))
    error_message = "Use the Azure DevOps organization name."
  }
}

variable "project" {
  type = string
}

variable "repository" {
  type = string
}

variable "tenant_id" {
  type = string
}

variable "runner_object_id" {
  type = string
}

variable "admin_managed_access" {
  description = "Use the Basic access an organization administrator assigned to this reader outside Terraform."
  type        = bool
  default     = false
  nullable    = false
}

provider "azuread" {
  tenant_id = var.tenant_id
  use_cli   = true
}

provider "azuredevops" {
  org_service_url = "https://dev.azure.com/${var.organization}"
  use_cli         = true
}

data "azuread_client_config" "operator" {}
data "azuredevops_project" "practice" {
  name = var.project
}
data "azuredevops_git_repository" "practice" {
  project_id = data.azuredevops_project.practice.id
  name       = var.repository
}

locals {
  name = "Caldova Git Reader ${data.azuredevops_git_repository.practice.id}"
  url  = "https://dev.azure.com/${var.organization}/${replace(urlencode(var.project), "+", "%20")}/_git/${replace(urlencode(var.repository), "+", "%20")}/"
}

resource "azuread_application" "reader" {
  display_name     = local.name
  sign_in_audience = "AzureADMyOrg"
  owners           = [data.azuread_client_config.operator.object_id]
  lifecycle {
    precondition {
      condition     = lower(data.azuread_client_config.operator.tenant_id) == lower(var.tenant_id)
      error_message = "Sign in to the Fabric practice tenant."
    }
  }
}

resource "azuread_service_principal" "reader" {
  client_id = azuread_application.reader.client_id
  owners    = [data.azuread_client_config.operator.object_id]
}

resource "azuredevops_service_principal_entitlement" "reader" {
  count                = var.admin_managed_access ? 0 : 1
  origin_id            = azuread_service_principal.reader.object_id
  account_license_type = "express" # Azure DevOps API name for Basic access.
}

data "azuredevops_service_principal" "reader" {
  count     = var.admin_managed_access ? 1 : 0
  origin_id = azuread_service_principal.reader.object_id
}

resource "azuredevops_group" "reader" {
  scope        = data.azuredevops_project.practice.id
  display_name = local.name
  members = [var.admin_managed_access ?
    data.azuredevops_service_principal.reader[0].descriptor :
    azuredevops_service_principal_entitlement.reader[0].descriptor
  ]
}

resource "azuredevops_project_permissions" "view_project" {
  project_id  = data.azuredevops_project.practice.id
  principal   = azuredevops_group.reader.id
  permissions = { GENERIC_READ = "Allow" }
}

resource "azuredevops_git_permissions" "read_sample" {
  project_id    = data.azuredevops_project.practice.id
  repository_id = data.azuredevops_git_repository.practice.id
  principal     = azuredevops_group.reader.id
  permissions   = { GenericRead = "Allow" }
}

output "reader" {
  value = {
    name             = local.name
    url              = local.url
    tenant_id        = var.tenant_id
    application_id   = azuread_application.reader.object_id
    client_id        = azuread_application.reader.client_id
    runner_object_id = var.runner_object_id
  }
  depends_on = [azuredevops_git_permissions.read_sample, azuredevops_project_permissions.view_project]
}
