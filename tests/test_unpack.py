"""Unpacking the shipped databases on a fresh host."""
import gzip
import os
import threading

import pytest

from oahu_solar import config as C
from oahu_solar import unpack


@pytest.fixture
def shipped(tmp_path, monkeypatch):
    src, data = tmp_path / "shipped", tmp_path / "data"
    src.mkdir()
    raw = os.urandom(6 << 20)
    packed = gzip.compress(raw, 1)
    (src / "permits.db.gz.part-aa").write_bytes(packed[:4 << 20])
    (src / "permits.db.gz.part-ab").write_bytes(packed[4 << 20:])
    (src / "buildings.db.gz").write_bytes(gzip.compress(b"buildings"))
    monkeypatch.setattr(unpack, "SHIPPED", src)
    monkeypatch.setattr(C, "DATA_DIR", data)
    monkeypatch.setattr(C, "PERMITS_DB", data / "permits.db")
    return src, data, raw


def test_sessions_arriving_together_all_see_a_whole_database(shipped, monkeypatch):
    _, data, raw = shipped
    real, written = unpack._unpack, []
    monkeypatch.setattr(unpack, "_unpack", lambda parts, dest: (written.append(dest.exists()), real(parts, dest)))
    start, seen = threading.Barrier(6), []

    def session():
        start.wait()
        unpack.unpack_shipped_data()
        seen.append((data / "permits.db").read_bytes() == raw)

    threads = [threading.Thread(target=session) for _ in range(6)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert seen == [True] * 6
    assert written.count(False) == 2  # each file unpacked once, by whoever came first
    assert sorted(p.name for p in data.iterdir()) == ["buildings.db", "permits.db"]


def test_incomplete_archive_is_never_published(shipped):
    src, data, _ = shipped
    (src / "permits.db.gz.part-ab").unlink()
    with pytest.raises(EOFError):
        unpack.unpack_shipped_data()
    assert [p.name for p in data.iterdir()] == ["buildings.db"]
