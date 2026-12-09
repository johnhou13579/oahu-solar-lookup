import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from oahu_solar import config as C  # noqa: E402
from oahu_solar import permits_db  # noqa: E402
from oahu_solar.ingest import build_database  # noqa: E402
from oahu_solar.lookup import Matcher  # noqa: E402

FIXTURE = ROOT / "tests" / "fixtures" / "permits_sample.csv"


@pytest.fixture(scope="session")
def fixture_db(tmp_path_factory):
    """permits.db built from ~730 real permit rows (see scripts/make_test_fixture.py)."""
    d = tmp_path_factory.mktemp("permits")
    db = d / "permits.db"
    orig = C.PARCEL_CSV
    C.PARCEL_CSV = d / "none.csv"  # no parcels for unit tests
    try:
        build_database(FIXTURE, db, log=lambda *a: None)
    finally:
        C.PARCEL_CSV = orig
    return db


@pytest.fixture(scope="session")
def matcher(fixture_db):
    return Matcher(permits_db.connect(fixture_db))


@pytest.fixture
def tracker(tmp_path):
    from oahu_solar import tracker as T
    return T.connect(tmp_path / "tracker.db")


REAL_DB_AVAILABLE = C.PERMITS_DB.exists()
