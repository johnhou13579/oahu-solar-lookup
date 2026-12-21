"""Oahu Solar Lookup — Streamlit entry point.   Run:  streamlit run app.py"""
import streamlit as st

from oahu_solar import config as C

st.set_page_config(page_title=C.APP_TITLE, page_icon="☀️", layout="wide", initial_sidebar_state="auto")

if not C.PERMITS_DB.exists():
    from oahu_solar.unpack import unpack_shipped_data  # hosted copy: databases ship packed in deploy/data
    with st.spinner("First start: unpacking the permit data (about a minute)…"):
        unpack_shipped_data()

if not C.PERMITS_DB.exists():
    st.title(C.APP_TITLE)
    st.error("The permit database has not been built yet.")
    st.code("source .venv/bin/activate\npython scripts/ingest.py", language="bash")
    st.stop()

# Import the pages here, on the main thread, before the background warm-up: map components (streamlit-folium)
# register themselves on import, and a registration made from a background thread is lost (blank map).
from oahu_solar.ui import arcadia_page, brand, pages, quick  # noqa: E402
from oahu_solar.ui.gate import require_password  # noqa: E402
from oahu_solar.ui.warm import warm_caches  # noqa: E402

warm_caches()       # once per server start, in the background (while the password screen shows)
require_password()  # only when APP_PASSWORD is set (hosted online)

check = st.Page(quick.quick_page, title="Quick Check", icon="🔋", url_path="check", default=True)
homes = st.Page(brand.brand_page, title="Sunrun Homes", icon="⭐", url_path="homes")
arcadia = st.Page(arcadia_page.arcadia_page, title="Arcadia, CA", icon="🌴", url_path="arcadia")
rowland = st.Page(arcadia_page.rowland_page, title="LA County East", icon="🏘", url_path="rowland")
lookup = st.Page(pages.lookup_page, title="Bulk Lookup", icon="🔎", url_path="lookup")
saved = st.Page(pages.saved_page, title="Saved Properties", icon="📋", url_path="saved")
lists = st.Page(pages.lists_page, title="Lists", icon="🗂️", url_path="lists")
history = st.Page(pages.history_page, title="Search History", icon="🕘", url_path="history")
data = st.Page(pages.data_page, title="Data & Backup", icon="🗄️", url_path="data")
st.session_state["_pages"] = {"lookup": lookup}

nav = st.navigation([check, homes, arcadia, rowland, lookup, saved, lists, history, data], position="top")
nav.run()
