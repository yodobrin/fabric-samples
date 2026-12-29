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
  default     = null

  validation {
    condition     = var.capacity_id == null || can(regex("(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.capacity_id))
    error_message = "Use the capacity GUID, not an Azure resource path."
  }
}

variable "capacity_name" {
  description = "Display name of the existing practice capacity, instead of capacity_id."
  type        = string
  default     = null

  validation {
    condition     = var.capacity_name == null ? true : trimspace(var.capacity_name) != ""
    error_message = "Enter the name of an existing Fabric capacity."
  }
}

variable "workspace_names" {
  description = "Exact workspace names. Omit for legacy installations with only stage workspaces."
  type = object({
    Dev        = string
    Preview    = string
    Test       = string
    Production = string
  })
  default = null

  validation {
    condition = var.workspace_names == null ? true : try(
      alltrue([for name in var.workspace_names : trimspace(name) == name && name != ""]) &&
      length(distinct([for name in var.workspace_names : lower(name)])) == 4, false
    )
    error_message = "Use four distinct, nonempty workspace names without surrounding spaces."
  }

  validation {
    condition     = var.workspace_names == null ? true : try(endswith(var.workspace_names.Preview, " Preview"), false)
    error_message = "Name the practice workspace '<prefix> Preview' for the model source action."
  }
}

variable "dev_git" {
  description = "Private repository for the initial Dev import. Set to null to connect manually in Fabric."
  default     = null
  type = object({
    provider      = string
    repository    = string
    branch        = optional(string, "dev")
    organization  = optional(string)
    project       = optional(string)
    owner         = optional(string)
    connection_id = optional(string)
  })

  validation {
    condition = var.dev_git == null ? true : (
      (var.dev_git.branch == "dev" || (var.dev_git.provider == "AzureDevOps" && var.dev_git.branch == "lab/start")) &&
      try(trimspace(var.dev_git.repository) != "" && !can(regex("[/<>]", var.dev_git.repository)), false) &&
      (var.dev_git.provider == "AzureDevOps" ? (
        try(trimspace(var.dev_git.organization) != "" && !can(regex("[/<>]", var.dev_git.organization)), false) &&
        try(trimspace(var.dev_git.project) != "" && !can(regex("[/<>]", var.dev_git.project)), false) &&
        var.dev_git.owner == null
        ) : (
        var.dev_git.provider == "GitHub" &&
        try(trimspace(var.dev_git.owner) != "" && !can(regex("[/<>]", var.dev_git.owner)), false) &&
        var.dev_git.organization == null && var.dev_git.project == null &&
        var.dev_git.connection_id != null
      )) &&
      (var.dev_git.connection_id == null || can(regex(
        "(?i)^[0-9a-f]{8}(-[0-9a-f]{4}){3}-[0-9a-f]{12}$", var.dev_git.connection_id
      )))
    )
    error_message = "Use dev (or lab/start for the Azure Repos trial), a repository name and either AzureDevOps with organization and project, or GitHub with owner and Fabric connection_id (GUID). For manual setup, set dev_git = null."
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
  model_stages  = toset(["Test", "Production"])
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
  id           = var.capacity_id
  display_name = var.capacity_name

  lifecycle {
    precondition {
      condition     = (var.capacity_id == null) != (var.capacity_name == null)
      error_message = "Set exactly one of capacity_name and capacity_id."
    }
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
  display_name = var.workspace_names == null ? "${var.name_prefix} ${each.key}" : var.workspace_names[each.key]
  capacity_id  = data.fabric_capacity.practice.id
  identity     = contains(local.model_stages, each.key) ? { type = "SystemAssigned" } : null
}

# Viewer grants SQL read access to the Warehouses in this practice workspace.
resource "fabric_workspace_role_assignment" "model_reader" {
  for_each     = local.model_stages
  workspace_id = fabric_workspace.practice[each.key].id
  principal = {
    id   = fabric_workspace.practice[each.key].identity.service_principal_id
    type = "ServicePrincipal"
  }
  role = "Viewer"
}

# Preview is a developer workspace, never a release stage or a runner grant.
resource "fabric_workspace" "preview" {
  count        = var.workspace_names == null ? 0 : 1
  display_name = var.workspace_names.Preview
  capacity_id  = data.fabric_capacity.practice.id
}

resource "fabric_workspace_git" "dev" {
  # Assign the empty stages before the provider starts importing items into Dev.
  depends_on = [fabric_deployment_pipeline.practice]

  count                   = var.dev_git == null ? 0 : 1
  workspace_id            = fabric_workspace.practice["Dev"].id
  initialization_strategy = "PreferRemote"
  # The populated branch supplies the initial contents of a new, empty Dev.
  options = {
    allow_override_items = true
  }
  git_provider_details = {
    git_provider_type = var.dev_git.provider
    organization_name = var.dev_git.organization
    project_name      = var.dev_git.project
    owner_name        = var.dev_git.owner
    repository_name   = var.dev_git.repository
    branch_name       = var.dev_git.branch
    directory_name    = "/workspace"
  }
  git_credentials = {
    source        = var.dev_git.connection_id == null ? "Automatic" : "ConfiguredConnection"
    connection_id = var.dev_git.connection_id
  }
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
  value = merge(
    { for name, workspace in fabric_workspace.practice : name => workspace.id },
    { for workspace in fabric_workspace.preview : "Preview" => workspace.id }
  )
}

output "deployment_pipeline_id" {
  value = fabric_deployment_pipeline.practice.id
}

output "stage_ids" {
  value = { for stage in fabric_deployment_pipeline.practice.stages : stage.display_name => stage.id }
}
