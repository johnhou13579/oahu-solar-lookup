"""Build the slow, shared caches (the Sunrun/Vivint home list, the address matcher) in a background thread as soon
as the server starts serving, so the first search doesn't wait for them. Matters on a small hosted server that
restarts after sleeping; harmless on a Mac."""
from __future__ import annotations

import threading

_started = False
_lock = threading.Lock()


def warm_caches() -> None:
    global _started
    with _lock:
        if _started:
            return
        _started = True
    from oahu_solar import config as C

    if not C.PERMITS_DB.exists():
        return
    def run():  # deliberately not tied to the visitor's page: it must survive their reruns
        try:
            from oahu_solar import buildings as B
            from oahu_solar.ui import brand, common as U
            brand.brand_homes(tuple(C.YOUR_BRANDS), B.version())
            U.matcher()
        except Exception:
            pass  # warming is only an optimisation; the page builds the same caches when it needs them

    threading.Thread(target=run, daemon=True, name="warm-caches").start()
