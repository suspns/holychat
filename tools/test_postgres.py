"""Optional integration run. Use a dedicated local test database and test Redis."""

import os
import secrets
import unittest
from unittest.mock import patch

from sqlalchemy import create_engine
from sqlalchemy.engine import make_url
from sqlalchemy.schema import CreateSchema, DropSchema

from tests import test_auth


def main():
    url = make_url(os.environ["HC_TEST_DATABASE_URL"])
    cache = os.environ["HC_TEST_REDIS_URL"]
    if (
        url.drivername != "postgresql+psycopg"
        or url.host != "127.0.0.1"
        or not cache.startswith("redis://127.0.0.1:")
    ):
        raise SystemExit("Use isolated loopback test services only")
    engine = create_engine(url, hide_parameters=True)
    schemas = []

    def isolated(directory):
        schema = "hctest_" + secrets.token_hex(10)
        with engine.begin() as db:
            db.execute(CreateSchema(schema))
        schemas.append(schema)
        test_url = url.update_query_dict({"options": "-csearch_path=" + schema})
        return dict(
            HC_HOME=directory,
            HC_MODE="dev",
            HC_DATABASE_URL=test_url.render_as_string(hide_password=False),
            HC_REDIS_URL=cache,
        )

    try:
        with patch.object(test_auth, "isolated_config", isolated):
            suite = unittest.defaultTestLoader.discover("tests", top_level_dir=".")
            result = unittest.TextTestRunner(verbosity=2).run(suite)
    finally:
        for name in schemas:
            with engine.begin() as db:
                db.execute(DropSchema(name, cascade=True))
        engine.dispose()
    if not result.wasSuccessful():
        raise SystemExit(1)


if __name__ == "__main__":
    main()
