terraform {
  required_version = ">= 1.8, < 2.0"
  required_providers {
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

variable "repository" {
  type     = string
  nullable = false
}

variable "release" {
  description = "Set only after configuring the release connection and environment."
  type = object({
    dev_id      = string
    test_id     = string
    prod_id     = string
    pipeline_id = string
    base        = string
    approvers   = string
    enabled     = optional(bool, false)
  })
  default = null
  validation {
    condition = var.release == null ? true : (
      can(regex("^[0-9a-f]{40}$", var.release.base)) &&
      can(regex("[^,[:space:]]", var.release.approvers)) &&
      length(distinct([var.release.dev_id, var.release.test_id, var.release.prod_id, var.release.pipeline_id])) == 4 &&
      alltrue([for id in [var.release.dev_id, var.release.test_id, var.release.prod_id, var.release.pipeline_id] :
        can(regex("(?i)^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$", id))
      ])
    )
    error_message = "Use distinct Fabric workspace and pipeline IDs, the full baseline commit, and a Production approver."
  }
}

provider "azuredevops" {
  org_service_url = "https://dev.azure.com/${var.organization}"
  use_cli         = true
}

data "azuredevops_project" "practice" {
  name = var.project
}

data "azuredevops_git_repository" "practice" {
  project_id = data.azuredevops_project.practice.id
  name       = var.repository
}

data "azuredevops_git_repository_file" "pipeline" {
  repository_id = data.azuredevops_git_repository.practice.id
  branch        = "refs/heads/dev"
  file          = "azure-pipelines.yml"
}

locals {
  enabled = var.release == null ? false : var.release.enabled
  variables = merge({ CALDOVA_ENABLED = tostring(local.enabled) }, var.release == null ? {} : {
    CALDOVA_DEV_ID      = var.release.dev_id
    CALDOVA_TEST_ID     = var.release.test_id
    CALDOVA_PROD_ID     = var.release.prod_id
    CALDOVA_PIPELINE_ID = var.release.pipeline_id
    CALDOVA_BASE        = var.release.base
    CALDOVA_APPROVERS   = var.release.approvers
  })
}

resource "azuredevops_build_definition" "caldova" {
  project_id              = data.azuredevops_project.practice.id
  name                    = var.repository
  queue_status            = "enabled"
  job_authorization_scope = "project"

  repository {
    repo_type   = "TfsGit"
    repo_id     = data.azuredevops_git_repository.practice.id
    branch_name = data.azuredevops_git_repository_file.pipeline.branch
    yml_path    = data.azuredevops_git_repository_file.pipeline.file
  }
  features {
    skip_first_run = true
  }
  dynamic "variable" {
    for_each = local.variables
    content {
      name           = variable.key
      value          = variable.value
      allow_override = false
    }
  }

  # A setup push can resolve protected resources before stage conditions run.
  # Branch-policy builds and manual baseline runs don't use the push trigger.
  dynamic "ci_trigger" {
    for_each = local.enabled ? [] : [1]
    content {
      override {
        branch_filter {
          exclude = ["*"]
        }
      }
    }
  }
  dynamic "ci_trigger" {
    for_each = local.enabled ? [1] : []
    content {
      use_yaml = true
    }
  }
}

resource "azuredevops_branch_policy_build_validation" "dev" {
  project_id = data.azuredevops_project.practice.id
  enabled    = true
  blocking   = true
  settings {
    display_name                = "Caldova PR"
    build_definition_id         = azuredevops_build_definition.caldova.id
    manual_queue_only           = false
    queue_on_source_update_only = false
    valid_duration              = 0
    scope {
      repository_id  = data.azuredevops_git_repository.practice.id
      repository_ref = data.azuredevops_git_repository_file.pipeline.branch
      match_type     = "Exact"
    }
  }
}

resource "azuredevops_branch_policy_min_reviewers" "dev" {
  # Don't add a policy if pipeline creation fails, for example on a name collision.
  depends_on = [azuredevops_build_definition.caldova]
  project_id = data.azuredevops_project.practice.id
  enabled    = true
  blocking   = true
  settings {
    reviewer_count               = 1
    submitter_can_vote           = false
    on_push_reset_approved_votes = true
    scope {
      repository_id  = data.azuredevops_git_repository.practice.id
      repository_ref = data.azuredevops_git_repository_file.pipeline.branch
      match_type     = "Exact"
    }
  }
}

output "pipeline_id" {
  description = "Azure Pipelines definition ID for the separate release configuration."
  value       = tonumber(azuredevops_build_definition.caldova.id)
}
