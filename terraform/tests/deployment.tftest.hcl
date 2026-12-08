mock_provider "databricks" {}

variables {
  catalog                  = "main"
  provisioner_principal_id = "33333333-3333-4333-8333-333333333333"
  pipeline_principal_id    = "11111111-1111-4111-8111-111111111111"
  agent_principal_id       = "22222222-2222-4222-8222-222222222222"
}

run "test_environment" {
  command = plan

  variables {
    environment = "test"
    schema_name = "ai_agent_test"
  }

  assert {
    condition     = databricks_pipeline.sales.development && databricks_pipeline.sales.serverless
    error_message = "Test pipeline must use serverless development mode."
  }

  assert {
    condition     = databricks_job.refresh_sales.max_concurrent_runs == 1
    error_message = "Refresh jobs must not overlap."
  }

  assert {
    condition     = databricks_grant.agent_schema.privileges == toset(["USE_SCHEMA", "SELECT"])
    error_message = "Agent grants must remain read-only."
  }

  assert {
    condition = one([
      for access in databricks_permissions.pipeline.access_control :
      access.permission_level
      if access.service_principal_name == var.provisioner_principal_id
    ]) == "CAN_MANAGE"
    error_message = "The provisioner must retain pipeline management permission."
  }

  assert {
    condition = one([
      for access in databricks_permissions.code.access_control :
      access.permission_level
      if access.service_principal_name == var.provisioner_principal_id
    ]) == "CAN_MANAGE"
    error_message = "The provisioner must retain workspace directory management permission."
  }

  assert {
    condition = one([
      for access in databricks_permissions.job.access_control :
      access.permission_level
      if access.service_principal_name == var.provisioner_principal_id
    ]) == "CAN_MANAGE"
    error_message = "The provisioner must retain job management permission."
  }
}

run "production_environment" {
  command = plan

  variables {
    environment = "production"
    schema_name = "ai_agent_production"
  }

  assert {
    condition     = !databricks_pipeline.sales.development && !databricks_pipeline.sales.continuous
    error_message = "Production must not use development or continuous execution."
  }

  assert {
    condition     = databricks_directory.code.path == "/Shared/terraform/databricks-ai-agent/production"
    error_message = "Production code must use its isolated workspace directory."
  }
}

run "dev_environment" {
  command = apply

  variables {
    environment = "dev"
    schema_name = "ai_agent_dev"
  }

  override_resource {
    target = databricks_volume.landing
    values = {
      volume_path = "/Volumes/main/ai_agent_dev/landing"
    }
  }

  assert {
    condition     = databricks_pipeline.sales.configuration["sales.source_path"] == "/Volumes/main/ai_agent_dev/landing/sales"
    error_message = "The pipeline must ingest from its managed environment volume."
  }

  assert {
    condition     = databricks_pipeline.sales.run_as[0].service_principal_name == var.pipeline_principal_id
    error_message = "The pipeline must run as the dedicated pipeline identity."
  }
}

run "reject_shared_identity" {
  command = plan

  variables {
    environment        = "dev"
    schema_name        = "ai_agent_dev"
    agent_principal_id = "11111111-1111-4111-8111-111111111111"
  }

  expect_failures = [databricks_schema.agent]
}

run "reject_shared_provisioner_identity" {
  command = plan

  variables {
    environment              = "dev"
    schema_name              = "ai_agent_dev"
    provisioner_principal_id = "11111111-1111-4111-8111-111111111111"
  }

  expect_failures = [databricks_schema.agent]
}
