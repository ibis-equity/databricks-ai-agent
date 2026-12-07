# `src/databricks_agent/__init__.py`

**Purpose:** identifies this directory as the `databricks_agent` Python package
and provides a short package-level description.

## Line-by-line annotations

- `"""Databricks-native AI agent."""` — The module docstring describes the
  package. Python exposes it as `databricks_agent.__doc__`; documentation tools
  can use it as the package summary. This statement does not import or
  initialize the application.

## What to remember

This file intentionally has no exports or startup behavior. Importing the
package itself is therefore lightweight; application startup is defined in
other modules.
