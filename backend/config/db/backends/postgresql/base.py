"""PostgreSQL backend that signs a fresh RDS IAM token for each connection."""

import os

import boto3
from django.db.backends.postgresql.base import DatabaseWrapper as PostgresDatabaseWrapper

_rds_client = None


class DatabaseWrapper(PostgresDatabaseWrapper):
    def get_new_connection(self, conn_params):
        params = conn_params.copy()
        host = params.get("host")
        user = params.get("user")
        if not host or not user:
            raise RuntimeError("RDS IAM authentication requires a database host and username.")

        port = int(params.get("port") or 5432)
        region = os.environ.get("AWS_REGION", "ap-south-1")
        global _rds_client
        if _rds_client is None:
            _rds_client = boto3.client("rds", region_name=region)
        params["password"] = _rds_client.generate_db_auth_token(
            DBHostname=host,
            Port=port,
            DBUsername=user,
            Region=region,
        )
        return super().get_new_connection(params)
