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
    """Keep this browser signed in: a cookie, plus the browser's own storage. Streamlit Community Cloud's servers
    don't pass cookies on to the app, so the storage copy is what brings you back in after a refresh."""
    import streamlit.components.v1 as components
    components.html(f"""<script>
const c = "{COOKIE}={good}; Max-Age=31536000; Path=/; SameSite=None; Secure";
for (const w of [window.parent, window.top]) {{
  try {{ w.document.cookie = c; }} catch (e) {{}}
  try {{ w.localStorage.setItem("{COOKIE}", "{good}"); }} catch (e) {{}}
}}
</script>""", height=0)


def _sign_in_from_storage(bad: bool) -> None:
    """On the password screen: if this browser saved a pass earlier, put it in the URL (?k=...) and reload once;
    the server checks it and removes it from the URL. A pass that no longer works (password changed) is deleted
    instead, so this can't loop."""
    import streamlit.components.v1 as components
    components.html(f"""<script>
let going = false;
for (const w of [window.parent, window.top]) {{
  try {{
    const t = w.localStorage.getItem("{COOKIE}");
    if ({str(bad).lower()}) {{ w.localStorage.removeItem("{COOKIE}"); continue; }}
    const u = new URL(w.location.href);
    if (t && !u.searchParams.has("k")) {{
      u.searchParams.set("k", t);
      // run the reload in the page's own context: this helper frame is sandboxed and may not navigate it
      w.eval("location.replace(" + JSON.stringify(u.toString()) + ")");
      going = true;
      break;
    }}
  }} catch (e) {{}}
}}
// nothing saved here: show the password screen now (it starts hidden so a saved sign-in doesn't flash it)
if (!going) for (const w of [window.parent, window.top]) {{ try {{ w.document.body.classList.add("osl-show"); }} catch (e) {{}} }}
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
    k = st.query_params.get("k")
    if k is not None:
        st.query_params.pop("k")  # never leave the pass in the address bar
    if (st.session_state.get("_authed") or hmac.compare_digest(st.context.cookies.get(COOKIE, ""), good)
            or (k is not None and hmac.compare_digest(k, good))):
        st.session_state["_authed"] = True
        if st.session_state.pop("_remember", False) or k is not None:
            _remember(good)
        return
    if k is None:  # hide the screen while the browser looks for a saved sign-in; shown anyway after 1.5 s
        st.markdown("""<style>
[data-testid="stMain"] {visibility:hidden; animation:osl-show 0s 1.5s forwards}
body.osl-show [data-testid="stMain"] {visibility:visible; animation:none}
@keyframes osl-show {to {visibility:visible}}
</style>""", unsafe_allow_html=True)
    st.markdown("### ☀️ Oahu Solar Lookup")
    _sign_in_from_storage(bad=k is not None)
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
