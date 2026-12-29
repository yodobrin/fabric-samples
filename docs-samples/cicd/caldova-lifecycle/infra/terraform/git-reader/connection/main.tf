terraform {
  required_version = ">= 1.11, < 2.0"
  required_providers {
    fabric = {
      source  = "microsoft/fabric"
      version = "= 1.16.0"
    }
  }
}

variable "reader" {
  type = object({
    name             = string
    url              = string
    tenant_id        = string
    application_id   = string
    client_id        = string
    runner_object_id = string
  })
}

variable "generation" {
  type     = number
  nullable = false
}

variable "git_reader_secret" {
  type      = string
  ephemeral = true
  sensitive = true
  nullable  = false
  validation {
    condition     = length(trimspace(var.git_reader_secret)) > 0
    error_message = "Use the Git reader helper to provide the credential."
  }
}

provider "fabric" {
  tenant_id = var.reader.tenant_id
  use_cli   = true
}

resource "fabric_connection" "git" {
  display_name      = var.reader.name
  connectivity_type = "ShareableCloud"
  connection_details = {
    type            = "AzureDevOpsSourceControl"
    creation_method = "AzureDevOpsSourceControl.Contents"
    parameters      = [{ name = "url", value = var.reader.url }]
  }
  credential_details = {
    credential_type      = "ServicePrincipal"
    skip_test_connection = false
    single_sign_on_type  = "None"
    service_principal_credentials = {
      client_id                = var.reader.client_id
      tenant_id                = var.reader.tenant_id
      client_secret_wo         = var.git_reader_secret
      client_secret_wo_version = var.generation
    }
  }
}

resource "fabric_connection_role_assignment" "runner" {
  connection_id = fabric_connection.git.id
  principal = {
    type = "ServicePrincipal"
    id   = var.reader.runner_object_id
  }
  role = "User"
}

output "connection_id" {
  value      = fabric_connection.git.id
  depends_on = [fabric_connection_role_assignment.runner]
}
