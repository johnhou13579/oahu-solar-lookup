"""Unpack the databases shipped in deploy/data (gzipped, split under GitHub's 100 MB file limit) on a host that
starts from the bare repo, e.g. Streamlit Community Cloud. Writes to a temp file first, so a half-finished unpack
never looks like a database. Streamlit runs every session as a thread of one process, so visitors arriving together
at first start all get here: one unpacks, the others wait for it."""
from __future__ import annotations

import os
import tempfile
import threading
import zlib
from pathlib import Path

from . import buildings
from . import config as C

SHIPPED = Path(__file__).resolve().parent.parent / "deploy" / "data"
_lock = threading.Lock()


def _unpack(parts: list[Path], dest: Path) -> None:
    """parts are one gzip stream cut into pieces, in name order."""
    if not parts or dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    # a name of its own: two writers sharing one temp file would publish it half-written
    fd, name = tempfile.mkstemp(prefix=f"{dest.name}.", suffix=".unpacking", dir=dest.parent)
    tmp = Path(name)
    try:
        d = zlib.decompressobj(wbits=31)  # gzip
        with open(fd, "wb") as out:
            for part in parts:
                with open(part, "rb") as f:
                    while chunk := f.read(1 << 20):
                        out.write(d.decompress(chunk))
            out.write(d.flush())
        if not d.eof:  # the gzip checksum is only verified at the end of the stream
            raise EOFError(f"{dest.name}: the shipped archive is incomplete")
        os.chmod(tmp, 0o644)  # mkstemp makes it private to this user
        tmp.replace(dest)
    finally:
        tmp.unlink(missing_ok=True)


def unpack_shipped_data() -> None:
    with _lock:
        # permits.db last: app.py takes its presence to mean everything is unpacked
        _unpack(sorted(SHIPPED.glob("buildings.db.gz")), buildings.db_path())
        _unpack(sorted(SHIPPED.glob("permits.db.gz.part-*")), C.PERMITS_DB)
