terraform {
  required_version = ">= 1.8, < 2.0"
  required_providers {
    azuread = {
      source  = "hashicorp/azuread"
      version = "= 3.10.0"
    }
    fabric = {
      source  = "microsoft/fabric"
      version = "= 1.16.0"
    }
  }
}

provider "azuread" {
  tenant_id = var.tenant_id
  use_cli   = true
}

provider "fabric" {
  tenant_id = var.tenant_id
  use_cli   = true
}

variable "tenant_id" {
  description = "Microsoft Entra tenant GUID for the practice capacity and release identity."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.tenant_id))
    error_message = "Use the practice directory (tenant) GUID."
  }
}

variable "capacity_id" {
  description = "Fabric capacity GUID of the existing active practice capacity."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.capacity_id))
    error_message = "Use the capacity GUID, not an Azure resource path."
  }
}

variable "runner_object_id" {
  description = "Optional enterprise application object ID, not the application client ID."
  type        = string
  default     = null

  validation {
    condition = var.runner_object_id == null || can(regex(
      "(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.runner_object_id
    ))
    error_message = "Use the runner enterprise application's object GUID."
  }
}

variable "name_prefix" {
  description = "Choose a unique prefix for each practice installation."
  type        = string
  default     = "Caldova Practice"
  nullable    = false
}

locals {
  stages        = ["Dev", "Test", "Production"]
  create_runner = var.runner_object_id == null
  runner = {
    id   = local.create_runner ? azuread_service_principal.runner[0].object_id : var.runner_object_id
    type = "ServicePrincipal"
  }
}

data "azuread_client_config" "operator" {
  count = local.create_runner ? 1 : 0
}

data "fabric_capacity" "practice" {
  id = var.capacity_id

  lifecycle {
    postcondition {
      condition     = self.state == "Active"
      error_message = "Select an active Fabric capacity in the practice tenant."
    }
  }
}

resource "azuread_application" "runner" {
  count            = local.create_runner ? 1 : 0
  display_name     = "${var.name_prefix} Release"
  sign_in_audience = "AzureADMyOrg"
  owners           = [data.azuread_client_config.operator[0].object_id]

  lifecycle {
    precondition {
      condition     = lower(data.azuread_client_config.operator[0].tenant_id) == lower(var.tenant_id)
      error_message = "Sign in to the practice tenant before creating the release application."
    }
  }
}

resource "azuread_service_principal" "runner" {
  count     = local.create_runner ? 1 : 0
  client_id = azuread_application.runner[0].client_id
  owners    = [data.azuread_client_config.operator[0].object_id]
}

# The operator runs Terraform and receives Admin on creation.
resource "fabric_workspace" "practice" {
  for_each     = toset(local.stages)
  display_name = "${var.name_prefix} ${each.key}"
  capacity_id  = data.fabric_capacity.practice.id
}

resource "fabric_workspace_role_assignment" "runner" {
  for_each     = fabric_workspace.practice
  workspace_id = each.value.id
  principal    = local.runner
  # Updating an existing semantic model requires Member in the target workspace.
  role = each.key == "Dev" ? "Contributor" : "Member"
}

resource "fabric_deployment_pipeline" "practice" {
  display_name = "${var.name_prefix} Pipeline"
  stages = [
    for name in local.stages : {
      display_name = name
      description  = "Caldova practice: ${name}"
      is_public    = false
      workspace_id = fabric_workspace.practice[name].id
    }
  ]
}

resource "fabric_deployment_pipeline_role_assignment" "runner" {
  deployment_pipeline_id = fabric_deployment_pipeline.practice.id
  principal              = local.runner
  role                   = "Admin"
}

output "runner_client_id" {
  description = "Client ID for federation with the Terraform-created application."
  value       = one(azuread_application.runner[*].client_id)
}

output "runner_tenant_id" {
  description = "Directory ID for the release service connection or workflow."
  value       = var.tenant_id
}

output "runner_object_id" {
  description = "Enterprise application object ID used for the Fabric role assignments."
  value       = local.runner.id
}

output "workspace_ids" {
  value = { for name, workspace in fabric_workspace.practice : name => workspace.id }
}

output "deployment_pipeline_id" {
  value = fabric_deployment_pipeline.practice.id
}

output "stage_ids" {
  value = { for stage in fabric_deployment_pipeline.practice.stages : stage.display_name => stage.id }
}
