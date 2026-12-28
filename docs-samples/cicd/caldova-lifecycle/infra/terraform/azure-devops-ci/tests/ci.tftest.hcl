mock_provider "azuredevops" {
  mock_data "azuredevops_project" {
    defaults = { id = "00000000-0000-0000-0000-000000000001" }
  }
  mock_data "azuredevops_git_repository" {
    defaults = { id = "00000000-0000-0000-0000-000000000002" }
  }
  mock_resource "azuredevops_build_definition" {
    defaults = { id = "123" }
  }
}

variables {
  organization = "example"
  project      = "Practice"
  repository   = "Recall lab"
  release = {
    dev_id      = "00000000-0000-0000-0000-000000000011"
    test_id     = "00000000-0000-0000-0000-000000000012"
    prod_id     = "00000000-0000-0000-0000-000000000013"
    pipeline_id = "00000000-0000-0000-0000-000000000014"
    base        = "0123456789abcdef0123456789abcdef01234567"
    approvers   = "Production reviewers"
  }
}

run "pr_only" {
  command = apply
  variables {
    release = null
  }
  assert {
    condition = (
      azuredevops_build_definition.caldova.features[0].skip_first_run &&
      azuredevops_build_definition.caldova.queue_status == "enabled" &&
      azuredevops_build_definition.caldova.repository[0].repo_id == data.azuredevops_git_repository.practice.id &&
      trimprefix(azuredevops_build_definition.caldova.repository[0].branch_name, "refs/heads/") == "dev" &&
      azuredevops_build_definition.caldova.repository[0].yml_path == "azure-pipelines.yml" &&
      azuredevops_build_definition.caldova.ci_trigger[0].use_yaml != true &&
      one(azuredevops_build_definition.caldova.ci_trigger[0].override[0].branch_filter).exclude == toset(["*"]) &&
      one(azuredevops_build_definition.caldova.variable).name == "CALDOVA_ENABLED" &&
      one(azuredevops_build_definition.caldova.variable).value == "false" &&
      !one(azuredevops_build_definition.caldova.variable).allow_override
    )
    error_message = "Allow policy builds but no initial run, push build or queue-time release override."
  }
  assert {
    condition = (
      azuredevops_branch_policy_build_validation.dev.enabled &&
      azuredevops_branch_policy_build_validation.dev.blocking &&
      azuredevops_branch_policy_build_validation.dev.settings[0].build_definition_id == output.pipeline_id &&
      !azuredevops_branch_policy_build_validation.dev.settings[0].manual_queue_only &&
      !azuredevops_branch_policy_build_validation.dev.settings[0].queue_on_source_update_only &&
      azuredevops_branch_policy_build_validation.dev.settings[0].valid_duration == 0 &&
      azuredevops_branch_policy_min_reviewers.dev.enabled &&
      azuredevops_branch_policy_min_reviewers.dev.blocking &&
      azuredevops_branch_policy_min_reviewers.dev.settings[0].reviewer_count == 1 &&
      !azuredevops_branch_policy_min_reviewers.dev.settings[0].submitter_can_vote &&
      azuredevops_branch_policy_min_reviewers.dev.settings[0].on_push_reset_approved_votes &&
      alltrue([for scope in [
        one(azuredevops_branch_policy_build_validation.dev.settings[0].scope),
        one(azuredevops_branch_policy_min_reviewers.dev.settings[0].scope)
        ] : scope.repository_id == data.azuredevops_git_repository.practice.id &&
        scope.repository_ref == "refs/heads/dev" && scope.match_type == "Exact"
      ])
    )
    error_message = "Only this repo's dev must require independent review and automatic validation on both branch updates."
  }
}

run "baseline" {
  command = apply
  assert {
    condition = (
      one(azuredevops_build_definition.caldova.ci_trigger[0].override[0].branch_filter).exclude == toset(["*"]) &&
      output.pipeline_id == run.pr_only.pipeline_id &&
      local.variables.CALDOVA_PIPELINE_ID == var.release.pipeline_id &&
      local.variables.CALDOVA_ENABLED == "false" &&
      alltrue([for v in azuredevops_build_definition.caldova.variable : !v.allow_override])
    )
    error_message = "The baseline uses the same pipeline with Fabric IDs, locked variables and pushes still disabled."
  }
}

run "authorized_release" {
  command = plan
  variables {
    release = merge(var.release, { enabled = true })
  }
  assert {
    condition = (
      azuredevops_build_definition.caldova.ci_trigger[0].use_yaml &&
      length(azuredevops_build_definition.caldova.ci_trigger[0].override) == 0 &&
      local.variables.CALDOVA_ENABLED == "true"
    )
    error_message = "Enable the YAML push trigger and the release flag together."
  }
}

run "missing_approver" {
  command = plan
  variables {
    release = merge(var.release, { enabled = true, approvers = " , " })
  }
  expect_failures = [var.release]
}
