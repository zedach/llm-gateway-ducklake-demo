"""Superset engine spec for Quack on Demand: DuckDB SQL behind Flight SQL."""
from superset.db_engine_specs.duckdb import DuckDBEngineSpec


class QoDEngineSpec(DuckDBEngineSpec):
    engine = "qod"
    engine_name = "Quack on Demand (Flight SQL)"
    default_driver = "flightsql"
    sqlalchemy_uri_placeholder = "qod://user:password@host:31338?tenant=acme&pool=bi"
