locals {
  workspace_root = "/Shared/terraform/databricks-ai-agent/${var.environment}"
  source_path    = "${databricks_volume.landing.volume_path}/sales"
  principals = toset([
    var.provisioner_principal_id,
    var.pipeline_principal_id,
    var.agent_principal_id,
  ])
}


resource "databricks_schema" "agent" {
  catalog_name  = var.catalog
  name          = var.schema_name
  comment       = "Dedicated ${var.environment} AI agent schema, managed by Terraform."
  force_destroy = false

  lifecycle {
    prevent_destroy = true
    precondition {
      condition = length(toset([
        var.provisioner_principal_id,
        var.pipeline_principal_id,
        var.agent_principal_id,
      ])) == 3
      error_message = "Provisioner, pipeline, and read-only agent must use different service principals."
    }
  }
}



resource "databricks_volume" "landing" {
  catalog_name = var.catalog
  schema_name  = databricks_schema.agent.name
  name         = "landing"
  volume_type  = "MANAGED"
  comment      = "Immutable input batches for ${var.environment} sales ingestion."

  lifecycle {
    prevent_destroy = true
  }
}

resource "databricks_grant" "catalog_use" {
  for_each   = local.principals
  catalog    = var.catalog
  principal  = each.value
  privileges = ["USE_CATALOG"]
}

resource "databricks_grant" "pipeline_schema" {
  schema     = databricks_schema.agent.id
  principal  = var.pipeline_principal_id
  privileges = ["USE_SCHEMA", "CREATE_TABLE", "CREATE_MATERIALIZED_VIEW", "SELECT", "MODIFY", "REFRESH"]
}

resource "databricks_grant" "pipeline_source" {
  volume     = databricks_volume.landing.id
  principal  = var.pipeline_principal_id
  privileges = ["READ_VOLUME"]
}

resource "databricks_grant" "agent_schema" {
  schema     = databricks_schema.agent.id
  principal  = var.agent_principal_id
  privileges = ["USE_SCHEMA", "SELECT"]
}

resource "databricks_directory" "code" {
  path = local.workspace_root
}

resource "databricks_permissions" "code" {
  directory_path = databricks_directory.code.path

  access_control {
    service_principal_name = var.provisioner_principal_id
    permission_level       = "CAN_MANAGE"
  }

  access_control {
    service_principal_name = var.pipeline_principal_id
    permission_level       = "CAN_READ"
  }
}

resource "databricks_workspace_file" "sales" {
  source = "${path.module}/../pipelines/sales.py"
  path   = "${databricks_directory.code.path}/sales.py"
}

resource "databricks_pipeline" "sales" {
  name        = "${var.environment}-agent-sales"
  catalog     = var.catalog
  schema      = databricks_schema.agent.name
  serverless  = true
  continuous  = false
  development = var.environment != "production"
  channel     = "CURRENT"

  configuration = {
    "sales.source_path" = local.source_path
  }

  run_as {
    service_principal_name = var.pipeline_principal_id
  }

  library {
    file {
      path = databricks_workspace_file.sales.workspace_path
    }
  }

  depends_on = [
    databricks_grant.catalog_use,
    databricks_grant.pipeline_schema,
    databricks_grant.pipeline_source,
    databricks_permissions.code,
  ]

  lifecycle {
    prevent_destroy = true
  }
}

resource "databricks_permissions" "pipeline" {
  pipeline_id = databricks_pipeline.sales.id

  access_control {
    service_principal_name = var.provisioner_principal_id
    permission_level       = "CAN_MANAGE"
  }

  access_control {
    service_principal_name = var.pipeline_principal_id
    permission_level       = "CAN_RUN"
  }

  access_control {
    service_principal_name = var.agent_principal_id
    permission_level       = "CAN_VIEW"
  }
}

resource "databricks_job" "refresh_sales" {
  name                = "${var.environment}-agent-refresh-sales"
  max_concurrent_runs = 1

  run_as {
    service_principal_name = var.pipeline_principal_id
  }

  task {
    task_key = "refresh"

    pipeline_task {
      pipeline_id  = databricks_pipeline.sales.id
      full_refresh = false
    }
  }

  depends_on = [databricks_permissions.pipeline]
}

resource "databricks_permissions" "job" {
  job_id = databricks_job.refresh_sales.id

  access_control {
    service_principal_name = var.provisioner_principal_id
    permission_level       = "CAN_MANAGE"
  }

  access_control {
    service_principal_name = var.pipeline_principal_id
    permission_level       = "CAN_MANAGE_RUN"
  }
}
