mock_provider "fabric" {
  mock_resource "fabric_connection" {
    defaults = { id = "00000000-0000-0000-0000-000000000004" }
  }
}

variables {
  reader = {
    name             = "Example reader"
    url              = "https://dev.azure.com/example/project/_git/repo/"
    tenant_id        = "00000000-0000-0000-0000-000000000000"
    application_id   = "00000000-0000-0000-0000-000000000001"
    client_id        = "00000000-0000-0000-0000-000000000002"
    runner_object_id = "00000000-0000-0000-0000-000000000003"
  }
  generation = 1
}

run "share_without_ownership" {
  command = apply
  variables {
    git_reader_secret = "first-dummy"
  }
  assert {
    condition = (
      fabric_connection.git.credential_details.service_principal_credentials.client_id == var.reader.client_id &&
      fabric_connection.git.credential_details.service_principal_credentials.client_secret_wo == null &&
      fabric_connection_role_assignment.runner.principal.id == var.reader.runner_object_id &&
      fabric_connection_role_assignment.runner.role == "User" &&
      output.connection_id == fabric_connection_role_assignment.runner.connection_id
    )
    error_message = "Use the reader's credential and share the connection with the runner as User."
  }
}

run "rotate" {
  command = apply
  variables {
    generation        = 2
    git_reader_secret = "replacement-dummy"
  }
  assert {
    condition = (
      fabric_connection.git.credential_details.service_principal_credentials.client_secret_wo_version == 2 &&
      fabric_connection.git.credential_details.service_principal_credentials.client_secret_wo == null
    )
    error_message = "Advance the public version, not the stored credential."
  }
}

run "reject_blank" {
  command = plan
  variables {
    git_reader_secret = " "
  }
  expect_failures = [var.git_reader_secret]
}
