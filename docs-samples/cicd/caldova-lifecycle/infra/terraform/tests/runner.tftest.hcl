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
}

variables {
  tenant_id   = "00000000-0000-0000-0000-000000000000"
  capacity_id = "00000000-0000-0000-0000-000000000002" # Mock capacity, pii-allow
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
