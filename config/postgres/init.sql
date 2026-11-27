-- Databases for the services that keep their own state on the shared Postgres.
-- QoD's control plane uses the default database; QoD creates the DuckLake catalog database itself.
CREATE DATABASE litellm;
CREATE DATABASE superset;
