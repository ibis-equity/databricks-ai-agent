output "schema" {
  value = databricks_schema.agent.id
}

output "source_path" {
  value = local.source_path
}

output "pipeline_id" {
  value = databricks_pipeline.sales.id
}

output "refresh_job_id" {
  value = databricks_job.refresh_sales.id
}

output "allowed_tables" {
  value = [
    "${var.catalog}.${var.schema_name}.sales_gold",
    "${var.catalog}.${var.schema_name}.sales_silver",
  ]
}
