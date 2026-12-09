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


def require_password() -> None:
    pw = os.environ.get("APP_PASSWORD", "")
    if not pw:
        try:  # Streamlit Community Cloud: Settings → Secrets → APP_PASSWORD = "..."
            pw = str(st.secrets.get("APP_PASSWORD", ""))
        except Exception:
            pw = ""
    if not pw:
        return
    good = _token(pw)
    if st.session_state.get("_authed") or hmac.compare_digest(st.context.cookies.get(COOKIE, ""), good):
        st.session_state["_authed"] = True
        return
    st.markdown("### ☀️ Oahu Solar Lookup")
    with st.form("login"):
        typed = st.text_input("Password", type="password")
        ok = st.form_submit_button("Open", type="primary", width="stretch")
    if ok:
        if hmac.compare_digest(_token(typed), good):
            st.session_state["_authed"] = True
            import streamlit.components.v1 as components
            # remember this browser for a year (the component frame shares the app's origin)
            components.html(f"""<script>
window.parent.document.cookie = "{COOKIE}={good}; Max-Age=31536000; Path=/; SameSite=Lax; Secure";
setTimeout(() => window.parent.location.reload(), 150);
</script>""", height=0)
        else:
            st.error("Wrong password.")
    st.stop()
