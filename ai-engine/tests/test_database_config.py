from app.core.database import normalize_database_url


def test_neon_url_uses_asyncpg_ssl_and_disables_prepared_statement_cache_for_pooler():
    url, connect_args = normalize_database_url(
        "postgresql://user:password@ep-example-pooler.region.aws.neon.tech/app?sslmode=require&channel_binding=require"
    )
    assert url.drivername == "postgresql+asyncpg"
    assert "sslmode" not in url.query
    assert "channel_binding" not in url.query
    assert connect_args["ssl"] == "require"
    assert connect_args["statement_cache_size"] == 0
