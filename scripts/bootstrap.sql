-- Run as a provisioning principal. Substitute catalog/schema if not using the defaults.
CREATE SCHEMA IF NOT EXISTS main.ai_agent;
CREATE VOLUME IF NOT EXISTS main.ai_agent.landing;
