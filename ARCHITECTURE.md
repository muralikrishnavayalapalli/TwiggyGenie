# Architecture

FastAPI owns HTTP routes. MCP tools and the web agent will call the same service layer for commerce rules. SQLAlchemy models store restaurant and dish data in PostgreSQL. The seed script loads the provided JSON and keeps dataset IDs.

The initial setup provides database configuration, models, one migration, repeatable dataset seeding and a database-backed health check. Commerce, authentication and agent services are added in later phases.
