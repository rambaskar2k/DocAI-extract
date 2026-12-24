"""Control page for the L/C extractor: start / stop the local app, and keep the share link handy.

  python control_panel.py        then open http://127.0.0.1:8600

- Start / Stop run or end the local Streamlit app (http://localhost:8501) on this PC.
- The Streamlit Cloud link (for collaborators) is saved here so you can copy it.
  The Cloud copy itself is started, rebooted or deleted from share.streamlit.io:
  Community Cloud has no API for that, and its apps sleep on their own when idle.

Standard library only. Listens on 127.0.0.1, so only this PC can use the controls.
"""
import html
import json
import os
import re
import subprocess
import sys
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs

HERE = Path(__file__).resolve().parent
APP = HERE / "app.py"
CONFIG = HERE / "control_panel.json"      # holds the cloud link; git-ignored
LOG = HERE / "streamlit_app.log"
PANEL_PORT = 8600
APP_PORT = 8501
LOCAL_URL = f"http://localhost:{APP_PORT}"
CLOUD_DASHBOARD = "https://share.streamlit.io"
WINDOWS = os.name == "nt"

_proc = None  # app started by this panel


def load_config():
    try:
        return json.loads(CONFIG.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {"cloud_url": ""}


def save_config(cfg):
    CONFIG.write_text(json.dumps(cfg, indent=2), encoding="utf-8")


def app_running():
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{APP_PORT}/_stcore/health", timeout=1.5) as r:
            return r.status == 200
    except OSError:
        return False


def pids_on_port(port):
    """PIDs listening on the port (for an app this panel did not start)."""
    if not WINDOWS:
        out = subprocess.run(["lsof", "-ti", f"tcp:{port}", "-sTCP:LISTEN"], capture_output=True, text=True).stdout
        return {int(p) for p in out.split()}
    out = subprocess.run(["netstat", "-ano", "-p", "TCP"], capture_output=True, text=True).stdout
    pids = set()
    for line in out.splitlines():
        parts = line.split()
        if len(parts) >= 5 and parts[3] == "LISTENING" and re.search(rf":{port}$", parts[1]):
            pids.add(int(parts[4]))
    return pids


def kill_tree(pid):
    if WINDOWS:
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        try:
            os.kill(pid, 15)
        except OSError:
            pass


def start_app():
    global _proc
    if app_running():
        return "The app is already running."
    log = open(LOG, "a", encoding="utf-8")
    flags = subprocess.CREATE_NO_WINDOW if WINDOWS else 0
    _proc = subprocess.Popen(
        [sys.executable, "-m", "streamlit", "run", str(APP),
         "--server.headless", "true", "--server.address", "127.0.0.1",
         "--server.port", str(APP_PORT), "--browser.gatherUsageStats", "false"],
        cwd=HERE, stdout=log, stderr=subprocess.STDOUT, creationflags=flags)
    return "Starting the app; it is ready in a few seconds."


def stop_app():
    global _proc
    pids = pids_on_port(APP_PORT)
    if _proc and _proc.poll() is None:
        pids.add(_proc.pid)
    if not pids:
        return "The app is not running."
    for pid in pids:
        kill_tree(pid)
    _proc = None
    return "The app was stopped."


PAGE = """<!DOCTYPE html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>L/C extractor control</title>
<style>
  body {{ margin: 0; font: 15px/1.5 system-ui, "Segoe UI", Roboto, sans-serif; background: #f6f7f9; color: #1d2330; }}
  main {{ max-width: 720px; margin: 40px auto; padding: 0 20px; }}
  h1 {{ font-size: 20px; margin: 0 0 4px; }}
  .sub {{ color: #5d6675; margin: 0 0 24px; }}
  .card {{ background: #fff; border: 1px solid #dde1e6; border-radius: 10px; padding: 18px 20px; margin-bottom: 16px; }}
  .card h2 {{ font-size: 15px; margin: 0 0 10px; }}
  .row {{ display: flex; gap: 10px; align-items: center; flex-wrap: wrap; }}
  .pill {{ display: inline-flex; align-items: center; gap: 6px; padding: 3px 10px; border-radius: 12px; font-size: 13px; font-weight: 600; }}
  .pill::before {{ content: ""; width: 8px; height: 8px; border-radius: 50%; background: currentColor; }}
  .on {{ background: #e6f4ec; color: #1d7a46; }}
  .off {{ background: #eef1f5; color: #5d6675; }}
  button, .btn {{ font: inherit; border: 1px solid #dde1e6; background: #fff; border-radius: 7px; padding: 7px 16px; cursor: pointer; color: inherit; text-decoration: none; }}
  .start {{ background: #1d7a46; border-color: #1d7a46; color: #fff; }}
  .stop {{ background: #b42318; border-color: #b42318; color: #fff; }}
  button:disabled {{ opacity: .45; cursor: default; }}
  input[type=url] {{ flex: 1; min-width: 260px; font: inherit; padding: 7px 10px; border: 1px solid #dde1e6; border-radius: 7px; }}
  code {{ background: #eef1f5; padding: 1px 6px; border-radius: 4px; }}
  .msg {{ background: #eef3fd; border: 1px solid #c9d8f6; color: #2457c5; padding: 8px 12px; border-radius: 8px; margin-bottom: 16px; }}
  .note {{ color: #5d6675; font-size: 13px; margin: 10px 0 0; }}
  ol {{ margin: 6px 0 0; padding-left: 20px; }} li {{ margin: 3px 0; }}
</style></head>
<body><main>
  <h1>L/C extractor control</h1>
  <p class="sub">Start or stop the app on this PC, and copy the link for collaborators.</p>
  {msg}
  <div class="card">
    <h2>Local app on this PC</h2>
    <div class="row">
      <span id="status" class="pill {pill_cls}">{pill_txt}</span>
      <form method="post" action="/start"><button class="start" id="b-start" {start_dis}>Start</button></form>
      <form method="post" action="/stop"><button class="stop" id="b-stop" {stop_dis}>Stop</button></form>
      <a class="btn" href="{local_url}" target="_blank" rel="noopener">Open {local_url}</a>
    </div>
    <p class="note">Only you can open this address. Use the Streamlit Cloud link below to share.</p>
  </div>

  <div class="card">
    <h2>Share link for collaborators (Streamlit Cloud)</h2>
    <form method="post" action="/cloud" class="row">
      <input type="url" name="cloud_url" placeholder="https://your-app.streamlit.app" value="{cloud_url}">
      <button>Save</button>
      <button type="button" id="copy" {copy_dis}>Copy link</button>
      {open_cloud}
    </form>
    <p class="note">Start, stop (sleep), reboot or delete the Cloud app, and invite viewers, at
      <a href="{dash}" target="_blank" rel="noopener">share.streamlit.io</a>.
      Cloud apps also sleep on their own when idle and wake when someone opens the link.</p>
  </div>

  <div class="card">
    <h2>First-time Streamlit Cloud setup</h2>
    <ol>
      <li>Open <a href="{dash}" target="_blank" rel="noopener">share.streamlit.io</a> and sign in with GitHub as <code>rambaskar2k</code>.</li>
      <li>Create app &rarr; repository <code>rambaskar2k/DocAI-extract</code>, branch <code>main</code>,
          main file <code>streamlit_poc/app.py</code>. Pick a URL, then Deploy.</li>
      <li>If the repo is private, the app is private too: under the app's Settings &rarr; Sharing, invite collaborators by email.</li>
      <li>Paste the app URL above and Save.</li>
    </ol>
    <p class="note">On Cloud, uploaded PDFs are processed on Streamlit's servers, not this PC, and scanned pages
      cannot be OCR'd (PaddleOCR is local only). Digital PDFs work fully.</p>
  </div>
</main>
<script>
  document.getElementById("copy")?.addEventListener("click", async (e) => {{
    const v = document.querySelector("input[name=cloud_url]").value;
    try {{ await navigator.clipboard.writeText(v); e.target.textContent = "Copied"; }}
    catch {{ e.target.textContent = "Select and copy manually"; }}
    setTimeout(() => (e.target.textContent = "Copy link"), 1800);
  }});
  async function poll() {{
    try {{
      const s = await (await fetch("/status")).json();
      const el = document.getElementById("status");
      el.className = "pill " + (s.running ? "on" : "off");
      el.textContent = s.running ? "Running" : "Stopped";
      document.getElementById("b-start").disabled = s.running;
      document.getElementById("b-stop").disabled = !s.running;
    }} catch {{}}
  }}
  setInterval(poll, 3000);
</script>
</body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):  # keep the console quiet
        pass

    def _send(self, body, ctype="text/html; charset=utf-8", status=200):
        data = body.encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", ctype)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def _redirect(self, msg):
        self.send_response(303)
        self.send_header("Location", "/?msg=" + urllib.request.quote(msg))
        self.end_headers()

    def do_GET(self):
        if self.path == "/status":
            return self._send(json.dumps({"running": app_running()}), "application/json")
        if not (self.path == "/" or self.path.startswith("/?")):
            return self._send("Not found", "text/plain", 404)
        msg = parse_qs(self.path.partition("?")[2]).get("msg", [""])[0]
        running = app_running()
        cloud = load_config().get("cloud_url", "")
        e = html.escape
        self._send(PAGE.format(
            msg=f'<div class="msg">{e(msg)}</div>' if msg else "",
            pill_cls="on" if running else "off", pill_txt="Running" if running else "Stopped",
            start_dis="disabled" if running else "", stop_dis="" if running else "disabled",
            local_url=LOCAL_URL, cloud_url=e(cloud), copy_dis="" if cloud else "disabled",
            open_cloud=f'<a class="btn" href="{e(cloud)}" target="_blank" rel="noopener">Open</a>' if cloud else "",
            dash=CLOUD_DASHBOARD))

    def do_POST(self):
        # Same-origin check: only this page may press the buttons
        origin = self.headers.get("Origin")
        if origin and origin not in (f"http://127.0.0.1:{PANEL_PORT}", f"http://localhost:{PANEL_PORT}"):
            return self._send("Forbidden", "text/plain", 403)
        length = int(self.headers.get("Content-Length") or 0)
        form = parse_qs(self.rfile.read(length).decode("utf-8"))
        if self.path == "/start":
            return self._redirect(start_app())
        if self.path == "/stop":
            return self._redirect(stop_app())
        if self.path == "/cloud":
            url = form.get("cloud_url", [""])[0].strip()
            if url and not re.match(r"^https://[\w.-]+(/.*)?$", url):
                return self._redirect("The link must start with https://")
            save_config({"cloud_url": url})
            return self._redirect("Share link saved." if url else "Share link cleared.")
        self._send("Not found", "text/plain", 404)


if __name__ == "__main__":
    print(f"Control page: http://127.0.0.1:{PANEL_PORT}  (Ctrl+C to quit; the app keeps its own state)")
    ThreadingHTTPServer(("127.0.0.1", PANEL_PORT), Handler).serve_forever()
