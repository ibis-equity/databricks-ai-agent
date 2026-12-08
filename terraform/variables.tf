variable "environment" {
  type        = string
  description = "Deployment environment, with isolated schema and remote state."

  validation {
    condition     = contains(["test", "dev", "production"], var.environment)
    error_message = "environment must be test, dev, or production."
  }
}

variable "catalog" {
  type        = string
  description = "Existing Unity Catalog catalog; Terraform does not create the catalog."

  validation {
    condition     = can(regex("^[A-Za-z_][A-Za-z0-9_]*$", var.catalog))
    error_message = "catalog must be a simple Unity Catalog identifier."
  }
}

variable "schema_name" {
  type        = string
  description = "Dedicated schema created and owned by this deployment."

  validation {
    condition     = can(regex("^[A-Za-z_][A-Za-z0-9_]*$", var.schema_name))
    error_message = "schema_name must be a simple Unity Catalog identifier."
  }
}

variable "pipeline_principal_id" {
  type        = string
  description = "Application ID of an existing workspace service principal used to run pipelines/jobs."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.pipeline_principal_id))
    error_message = "pipeline_principal_id must be a service principal application UUID."
  }
}

variable "agent_principal_id" {
  type        = string
  description = "Application ID of the existing read-only agent service principal."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.agent_principal_id))
    error_message = "agent_principal_id must be a service principal application UUID."
  }
}

variable "provisioner_principal_id" {
  type        = string
  description = "Application ID of the service principal used to provision Terraform resources."

  validation {
    condition     = can(regex("^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$", var.provisioner_principal_id))
    error_message = "provisioner_principal_id must be a service principal application UUID."
  }
}
