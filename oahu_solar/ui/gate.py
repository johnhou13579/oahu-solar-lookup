"""Password screen for when the app is hosted online (it shows homeowner names, so it must not be open).

Off unless the APP_PASSWORD environment variable is set, so running on your own Mac is unchanged. After the right
password the browser keeps a cookie for a year, so a phone's home-screen icon opens straight into the app.
"""
from __future__ import annotations

import hashlib
import hmac
import os

import streamlit as st

COOKIE = "osl_auth"


def _token(pw: str) -> str:
    return hashlib.sha256(("oahu-solar-lookup:" + pw).encode()).hexdigest()


def _remember(good: str) -> None:
    """Try to keep this browser signed in for a year. Best effort: if the browser refuses the cookie (some hosts
    wrap the app in frames), you're still in for this visit and simply get asked again next time."""
    import streamlit.components.v1 as components
    components.html(f"""<script>
const c = "{COOKIE}={good}; Max-Age=31536000; Path=/; SameSite=None; Secure";
for (const w of [window.parent, window.top]) {{ try {{ w.document.cookie = c; }} catch (e) {{}} }}
</script>""", height=0)


def require_password() -> None:
    pw = os.environ.get("APP_PASSWORD", "")
    if not pw:
        try:  # Streamlit Community Cloud: Settings → Secrets → APP_PASSWORD = "..."
            pw = str(st.secrets.get("APP_PASSWORD", ""))
        except Exception:
            pw = ""
    pw = pw.strip()
    if not pw:
        return
    good = _token(pw)
    if st.session_state.get("_authed") or hmac.compare_digest(st.context.cookies.get(COOKIE, ""), good):
        st.session_state["_authed"] = True
        if st.session_state.pop("_remember", False):
            _remember(good)
        return
    st.markdown("### ☀️ Oahu Solar Lookup")
    with st.form("login"):
        typed = st.text_input("Password", type="password")
        ok = st.form_submit_button("Open", type="primary", width="stretch")
    if ok:
        if hmac.compare_digest(_token(typed.strip()), good):
            st.session_state["_authed"] = True   # in right away, no reload
            st.session_state["_remember"] = True
            st.rerun()
        st.error("Wrong password.")
    st.stop()
