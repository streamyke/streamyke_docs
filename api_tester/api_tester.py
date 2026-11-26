

import json
import sys
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_HOST = "https://developers.streamyke.com"
PORT = 8787
# Subtitle files are fetched through here too (browsers need it for <track>);
# only from these hosts, so this is not an open proxy.
SUBTITLE_HOSTS = ("r2.cloudflarestorage.com", "streamyke.com")

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>StreamyKe API tester</title>
<style>
  :root { color-scheme: dark; --bg:#0b0d12; --panel:#151925; --line:#262c3d; --text:#eef2f8; --muted:#97a1b6; --brand:#ff2d55; }
  * { box-sizing: border-box; }
  body { margin:0; font:15px/1.5 system-ui, sans-serif; background:var(--bg); color:var(--text); }
  main { max-width:1100px; margin:0 auto; padding:16px; }
  h1 { font-size:20px; margin:4px 0 12px; } h1 span { color:var(--brand); }
  .panel { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px; margin-bottom:14px; }
  .row { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
  input, select, button { font:inherit; color:var(--text); background:#0e1118; border:1px solid var(--line); border-radius:8px; padding:8px 10px; }
  input { flex:1; min-width:200px; } button { cursor:pointer; background:var(--brand); border-color:var(--brand); font-weight:600; }
  button.ghost { background:transparent; border-color:var(--line); font-weight:500; }
  .muted { color:var(--muted); font-size:13px; } .env { font-weight:700; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(150px,1fr)); gap:10px; margin-top:10px; }
  .card { background:#0e1118; border:1px solid var(--line); border-radius:10px; overflow:hidden; cursor:pointer; text-align:left; padding:0; font-weight:400; }
  .card img { width:100%; aspect-ratio:2/3; object-fit:cover; display:block; background:#222; }
  .card div { padding:6px 8px; font-size:13px; }
  .ep { display:block; width:100%; text-align:left; margin:4px 0; background:#0e1118; border-color:var(--line); font-weight:400; }
  video { width:100%; max-height:480px; background:#000; border-radius:10px; margin-top:10px; }
  pre { background:#05070b; border:1px solid var(--line); border-radius:10px; padding:10px; overflow:auto; max-height:420px; font-size:12px; }
  .err { color:#ff8a8a; } .ok { color:#7ee2a8; }
</style></head>
<body><main>
  <h1>StreamyKe <span>API tester</span></h1>
  <div class="panel">
    <div class="row">
      <input id="key" type="password" placeholder="Paste an API key: test_... (sandbox) or sk_live_... (production)" autocomplete="off">
      <button class="ghost" type="button" id="show">Show</button>
    </div>
    <p class="muted">Environment: <span class="env" id="env">none</span> &middot; Requests left: <span id="left">-</span> &middot; The key stays in this page and this computer.</p>
  </div>

  <div class="panel">
    <div class="row">
      <select id="kind"><option value="movies">Movies</option><option value="shows">TV shows</option></select>
      <input id="q" placeholder="Search by name, e.g. spider man or money heist">
      <button id="go" type="button">Search</button>
    </div>
    <div id="results" class="grid"></div>
  </div>

  <div class="panel" id="detail" hidden>
    <h2 id="dtitle" style="margin:0 0 6px;font-size:18px"></h2>
    <div id="seasons" class="row"></div>
    <div id="episodes"></div>
    <div id="sources" class="row" style="margin-top:8px"></div>
    <video id="player" controls playsinline></video>
  </div>

  <div class="panel">
    <div class="row"><strong>Last response</strong> <span id="status" class="muted"></span></div>
    <pre id="raw">Nothing yet.</pre>
  </div>
</main>
<script src="https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js"></script>
<script>
const $ = (id) => document.getElementById(id);
let hls = null;

function base() {
  const key = $("key").value.trim();
  if (key.startsWith("test_")) return "/api/sandbox/v1";
  if (key.startsWith("sk_live_")) return "/api/developers/v1";
  return null;
}
function paintEnv() {
  const b = base();
  $("env").textContent = b ? (b.includes("sandbox") ? "Sandbox" : "Production") : "paste a key";
}
$("key").addEventListener("input", paintEnv);
$("show").onclick = () => { const k = $("key"); k.type = k.type === "password" ? "text" : "password"; };

// Every call goes to this little server, which forwards it to the API.
async function api(pathAndQuery) {
  const b = base();
  if (!b) { $("raw").textContent = "Paste a test_ or sk_live_ key first."; throw new Error("no key"); }
  const path = pathAndQuery.startsWith("/api/") ? pathAndQuery : b + pathAndQuery;
  const res = await fetch(path, { headers: { Authorization: "Bearer " + $("key").value.trim() } });
  const text = await res.text();
  let data = null; try { data = JSON.parse(text); } catch (e) {}
  $("status").innerHTML = '<span class="' + (res.ok ? "ok" : "err") + '">' + res.status + "</span> GET " + path;
  $("raw").textContent = data ? JSON.stringify(data, null, 2) : text;
  const left = res.headers.get("X-Developer-Requests-Remaining");
  if (left !== null) $("left").textContent = left;
  if (!res.ok) throw new Error((data && data.detail) || ("HTTP " + res.status));
  return data;
}
// The API returns absolute links (e.g. an episode row's "url"); call them through here too.
const local = (url) => { const u = new URL(url); return u.pathname + u.search; };

async function search() {
  const kind = $("kind").value, q = $("q").value.trim();
  const data = await api("/" + kind + "/?page_size=24" + (q ? "&q=" + encodeURIComponent(q) : ""));
  const box = $("results"); box.innerHTML = "";
  if (!data.results.length) box.innerHTML = '<p class="muted">Nothing found.</p>';
  for (const t of data.results) {
    const card = document.createElement("button");
    card.className = "card"; card.type = "button";
    card.innerHTML = '<img alt="" loading="lazy"><div></div>';
    card.querySelector("img").src = t.poster || "";
    card.querySelector("div").textContent = t.title + (t.release_year ? " (" + t.release_year + ")" : "");
    card.onclick = () => (kind === "movies" ? openMovie(t.code) : openShow(t.code)).catch(() => {});
    box.appendChild(card);
  }
}

function resetDetail(title) {
  $("detail").hidden = false; $("dtitle").textContent = title;
  $("seasons").innerHTML = ""; $("episodes").innerHTML = ""; $("sources").innerHTML = "";
  stop();
}

async function openMovie(code) {
  const m = await api("/movies/" + encodeURIComponent(code) + "/");
  resetDetail(m.title + (m.release_year ? " (" + m.release_year + ")" : ""));
  offer(m);
}

async function openShow(code) {
  const s = await api("/shows/" + encodeURIComponent(code) + "/");
  resetDetail(s.title + " - choose a season");
  if (!(s.seasons || []).length) $("seasons").innerHTML = '<span class="muted">No seasons with episodes yet.</span>';
  for (const season of s.seasons || []) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "ghost";
    b.textContent = season.display_title || ("Season " + season.season_number);
    b.onclick = () => openSeason(season).catch(() => {});
    $("seasons").appendChild(b);
  }
}

async function openSeason(season) {
  const data = await api(local(season.episodes_url));  // the list: no video links here
  const box = $("episodes"); box.innerHTML = "";
  for (const ep of data.results) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "ep";
    b.textContent = "E" + ep.episode_number + " - " + ep.title + (ep.duration ? " (" + ep.duration + " min)" : "");
    b.onclick = async () => {  // the detail: this is where the video links are
      const detail = await api(local(ep.url));
      $("dtitle").textContent = "S" + detail.season_number + " E" + detail.episode_number + " - " + detail.title;
      offer(detail);
    };
    box.appendChild(b);
  }
}

function offer(item) {
  const box = $("sources"); box.innerHTML = ""; stop();
  const sources = item.video_sources || [];
  if (!sources.length) { box.innerHTML = '<span class="muted">No video_sources in this response.</span>'; return; }
  sources.forEach((src, i) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = i ? "ghost" : "";
    b.textContent = "Play " + src.kind + " - " + src.label + (src.height ? " " + src.height + "p" : "");
    b.onclick = () => play(src, item.subtitles || []);
    box.appendChild(b);
  });
  play(sources[0], item.subtitles || []);
}

function stop() {
  if (hls) { hls.destroy(); hls = null; }
  const v = $("player"); v.pause(); v.removeAttribute("src"); v.innerHTML = ""; v.load();
}

function play(src, subtitles) {
  stop();
  const v = $("player");
  for (const s of subtitles) {  // fetched through here: browsers need it for <track>
    const t = document.createElement("track");
    t.kind = "subtitles"; t.label = s.label; t.srclang = s.language;
    t.src = "/vtt?u=" + encodeURIComponent(s.src);
    if (s.default) t.default = true;
    v.appendChild(t);
  }
  if (src.kind === "hls" && !v.canPlayType("application/vnd.apple.mpegurl") && window.Hls && Hls.isSupported()) {
    hls = new Hls(); hls.loadSource(src.url); hls.attachMedia(v);
    hls.on(Hls.Events.ERROR, (_e, d) => { if (d.fatal) $("status").innerHTML = '<span class="err">HLS error: ' + d.details + "</span>"; });
  } else {
    v.src = src.url;
  }
  v.play().catch(() => {});
}

$("go").onclick = () => search().catch(() => {});
$("q").addEventListener("keydown", (e) => { if (e.key === "Enter") search().catch(() => {}); });
paintEnv();
</script>
</body></html>
"""


class Handler(BaseHTTPRequestHandler):
    def log_message(self, fmt, *args):  # quiet: no request lines, and never the key
        pass

    def _send(self, status, body, content_type, extra=None):
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in (extra or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path in ("/", "/index.html"):
            return self._send(200, PAGE.encode("utf-8"), "text/html; charset=utf-8")
        if self.path.startswith("/api/"):
            return self._forward_api()
        if self.path.startswith("/vtt?"):
            return self._forward_subtitle()
        return self._send(404, b"Not found", "text/plain")

    def _forward_api(self):
        request = urllib.request.Request(
            API_HOST + self.path,
            headers={
                "Authorization": self.headers.get("Authorization", ""),
                "Accept": "application/json",
                "User-Agent": "streamyke-api-tester",
            },
        )
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                status, body, headers = response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:
            status, body, headers = error.code, error.read(), error.headers
        except urllib.error.URLError as error:
            message = json.dumps({"detail": "Could not reach the API: %s" % error.reason})
            return self._send(502, message.encode("utf-8"), "application/json")
        extra = {
            name: headers[name]
            for name in (
                "X-Developer-Requests-Remaining",
                "X-Developer-Quota-Expires",
                "X-Developer-Grace-Requests-Used",
            )
            if headers.get(name)
        }
        self._send(status, body, headers.get("Content-Type", "application/json"), extra)

    def _forward_subtitle(self):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        url = (query.get("u") or [""])[0]
        host = urllib.parse.urlsplit(url).hostname or ""
        if not url.startswith("https://") or not any(
            host == allowed or host.endswith("." + allowed) for allowed in SUBTITLE_HOSTS
        ):
            return self._send(400, b"Not a StreamyKe subtitle link", "text/plain")
        try:
            with urllib.request.urlopen(url, timeout=30) as response:
                body = response.read()
        except (urllib.error.URLError, ValueError):
            return self._send(502, b"WEBVTT\n\n", "text/vtt")
        self._send(200, body, "text/vtt; charset=utf-8")


def main():
    server = ThreadingHTTPServer(("127.0.0.1", PORT), Handler)
    url = "http://127.0.0.1:%d/" % PORT
    print("StreamyKe API tester running at %s  (Ctrl+C to stop)" % url)
    if "--no-browser" not in sys.argv:
        try:
            webbrowser.open(url)
        except Exception:  # noqa: BLE001 -- just open it yourself
            pass
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
        sys.exit(0)


if __name__ == "__main__":
    main()
