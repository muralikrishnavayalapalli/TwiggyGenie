# Architecture

FastAPI owns HTTP routes. MCP tools and the web agent call the same commerce service layer. SQLAlchemy stores dataset, user profiles, hashed bearer-token records, carts, order snapshots and timestamps in PostgreSQL. Seeding preserves dataset IDs.

Phase 2 uses PBKDF2 password hashes and SHA-256 hashes of random bearer tokens. User ownership comes from validated tokens; cart and order reads/writes are scoped to that user. Order item names and prices are snapshotted at checkout.

Order status is derived from persisted UTC placed-at time rather than in-memory simulator state. Search ETA uses Haversine distance, a configurable road factor and speed, with city-center coordinates if no geocoded profile address exists.
