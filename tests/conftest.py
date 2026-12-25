import os

import pytest
from sqlalchemy import create_engine

from querypilot.database import Database
from querypilot.demo_data import build_sqlite, metadata, seed


@pytest.fixture(scope="session")
def database_url(tmp_path_factory):
    """SQLite by default. Set TEST_DATABASE_URL to an empty MySQL database to test MySQL."""
    url = os.environ.get("TEST_DATABASE_URL")
    if not url:
        yield f"sqlite:///{build_sqlite(tmp_path_factory.mktemp('db') / 'demo.db')}"
        return
    engine = create_engine(url)
    seed(engine)
    yield url
    metadata.drop_all(engine)


@pytest.fixture(scope="session")
def db(database_url):
    return Database(database_url)
