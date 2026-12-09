"""Unpack the databases shipped in deploy/data (gzipped, split under GitHub's 100 MB file limit) on a host that
starts from the bare repo, e.g. Streamlit Community Cloud. Writes to a temp file first, so a half-finished unpack
never looks like a database."""
from __future__ import annotations

import os
import zlib
from pathlib import Path

from . import buildings
from . import config as C

SHIPPED = Path(__file__).resolve().parent.parent / "deploy" / "data"


def _unpack(parts: list[Path], dest: Path) -> None:
    """parts are one gzip stream cut into pieces, in name order."""
    if not parts or dest.exists():
        return
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(f"{dest.name}.{os.getpid()}.unpacking")
    d = zlib.decompressobj(wbits=31)  # gzip
    with open(tmp, "wb") as out:
        for part in parts:
            with open(part, "rb") as f:
                while chunk := f.read(1 << 20):
                    out.write(d.decompress(chunk))
        out.write(d.flush())
    if not dest.exists():
        tmp.replace(dest)
    else:  # another session finished first
        tmp.unlink(missing_ok=True)


def unpack_shipped_data() -> None:
    _unpack(sorted(SHIPPED.glob("permits.db.gz.part-*")), C.PERMITS_DB)
    _unpack(sorted(SHIPPED.glob("buildings.db.gz")), buildings.db_path())
