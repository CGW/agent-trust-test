def ch_conn():
    """Connection settings: CH_TARGET=cloud -> his ClickHouse Cloud trial service; default -> public playground (demo user)."""
    import os
    if os.environ.get("CH_TARGET") == "cloud":
        return {"host": os.environ["CH_CLOUD_HOST"], "port": "443", "user": os.environ.get("CH_CLOUD_USER", "default"),
                "password": os.environ["CH_CLOUD_PASSWORD"]}
    return {"host": "sql-clickhouse.clickhouse.com", "port": "443", "user": "demo", "password": ""}
