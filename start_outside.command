#!/bin/bash
# Double-click to run Oahu Solar Lookup for use on your phone anywhere (cell data, any Wi-Fi).
# The app stays on this Mac; Tailscale makes a private HTTPS link that only your own signed-in devices can open.
# Keep this window open and the Mac plugged in. Close the window (or Ctrl+C) to stop.
cd "$(dirname "$0")" || exit 1
PORT=8501

TS=$(command -v tailscale || echo /Applications/Tailscale.app/Contents/MacOS/Tailscale)
if [ ! -x "$TS" ]; then
  echo "Tailscale isn't installed. Get it from https://tailscale.com/download (Mac and your phone), sign in"
  echo "with the same account on both, then double-click this again."
  read -r -p "Press Enter to close." _; exit 1
fi

# HTTPS link for this Mac on your private network (GPS and Copy need HTTPS on a phone)
"$TS" serve --bg "$PORT" >/dev/null 2>&1 || "$TS" serve --bg --https=443 "http://127.0.0.1:$PORT"
URL=$("$TS" serve status 2>/dev/null | grep -o 'https://[^ ]*' | head -1)

echo
echo "  On your phone (Tailscale app switched on), open:"
echo "     ${URL:-https://<this-mac-name>.<your-tailnet>.ts.net}  (also shown in: tailscale serve status)"
echo "  Tip: Share → Add to Home Screen, so it opens like an app."
echo

# caffeinate keeps the Mac awake while the app runs. Leave the lid open: closing it sleeps a laptop anyway.
exec caffeinate -dims .venv/bin/streamlit run app.py --server.port "$PORT" --server.address 127.0.0.1 \
     --server.headless true --browser.gatherUsageStats false
