terraform {
  required_version = ">= 1.8, < 2.0"
  required_providers {
    fabric = {
      source  = "microsoft/fabric"
      version = "= 1.16.0"
    }
  }
}

provider "fabric" {
  use_cli = true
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
  description = "Microsoft Entra object ID of the runner's enterprise application, not its client ID."
  type        = string
  nullable    = false

  validation {
    condition     = can(regex("(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.runner_object_id))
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
  stages = ["Dev", "Test", "Production"]
  runner = {
    id   = var.runner_object_id
    type = "ServicePrincipal"
  }
}

# The operator runs Terraform and receives Admin on creation.
resource "fabric_workspace" "practice" {
  for_each     = toset(local.stages)
  display_name = "${var.name_prefix} ${each.key}"
  capacity_id  = var.capacity_id
}

resource "fabric_workspace_role_assignment" "runner" {
  for_each     = fabric_workspace.practice
  workspace_id = each.value.id
  principal    = local.runner
  role         = "Contributor"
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

output "workspace_ids" {
  value = { for name, workspace in fabric_workspace.practice : name => workspace.id }
}

output "deployment_pipeline_id" {
  value = fabric_deployment_pipeline.practice.id
}

output "stage_ids" {
  value = { for stage in fabric_deployment_pipeline.practice.stages : stage.display_name => stage.id }
}
