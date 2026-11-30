terraform {
  required_version = ">= 1.9.0, < 2.0.0"

  required_providers {
    databricks = {
      source  = "databricks/databricks"
      version = "~> 1.145.0"
    }
  }

  backend "remote" {}
}

provider "databricks" {
  # Workspace URL and OAuth M2M credentials come from DATABRICKS_* environment variables.
}
