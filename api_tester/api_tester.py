#!/usr/bin/env python3
"""StreamyKe Developer API tester.

A page plus a tiny local server for trying the Developer API with your own key:
search, open a movie or a show's season and episode, play the video the API
returns, download a title's video file and subtitles (Beta), and see
the raw JSON and your remaining requests after every call.

    python3 api_tester.py                # macOS / Linux, opens http://127.0.0.1:8787
    py api_tester.py                     # Windows
    python3 api_tester.py --port 9000    # another port
    python3 api_tester.py --no-browser   # open the page yourself

Standard-library Python 3.8 or newer; nothing to install.

Why a server and not a plain .html file: a browser blocks a page opened from
disk from calling the API, and a key should not live in a web page. This
server listens on this computer only, forwards the page's API calls to
developers.streamyke.com, and never stores or logs the key.
"""

import sys

if sys.version_info < (3, 8):
    sys.exit("The StreamyKe API tester needs Python 3.8 or newer.")

import argparse
import http.client
import json
import socket
import socketserver
import ssl
import threading
import urllib.error
import urllib.parse
import urllib.request
import webbrowser
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

API_HOST = "https://developers.streamyke.com"
DEFAULT_PORT = 8787
PORT_ATTEMPTS = 10  # 8787 busy? try 8788, 8789, ...
TIMEOUT = 30
USER_AGENT = "streamyke-api-tester/3"

# Only the Developer API is forwarded, nothing else on the host.
API_PREFIXES = ("/api/developers/v1/", "/api/sandbox/v1/")
QUOTA_HEADERS = (
    "X-Developer-Requests-Remaining",
    "X-Developer-Quota-Expires",
    "X-Developer-Grace-Requests-Used",
)
# Subtitle files are fetched through here too (browsers need it for <track>);
# only from these hosts, so this is not an open proxy.
SUBTITLE_HOSTS = ("r2.cloudflarestorage.com", "streamyke.com")
MAX_SUBTITLE_BYTES = 5 * 1024 * 1024

CERTIFICATE_HINT = (
    "Python could not verify the API's HTTPS certificate. On macOS, open "
    "Applications > Python 3.x and run 'Install Certificates.command' "
    "(or run: python3 -m pip install certifi), then start the tester again."
)

PAGE = r"""<!doctype html>
<html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1,viewport-fit=cover">
<meta name="referrer" content="no-referrer">
<title>StreamyKe API tester</title>
<link rel="preconnect" href="https://cdn.jsdelivr.net" crossorigin>
<style>
  :root { color-scheme: dark; --bg:#0b0d12; --panel:#151925; --field:#0e1118; --line:#262c3d; --text:#eef2f8; --muted:#97a1b6; --brand:#ff2d55; --ok:#7ee2a8; --err:#ff8a8a; }
  * { box-sizing: border-box; }
  html { -webkit-text-size-adjust: 100%; text-size-adjust: 100%; }
  body { margin:0; font:15px/1.5 system-ui, -apple-system, "Segoe UI", Roboto, sans-serif; background:var(--bg); color:var(--text); }
  main { max-width:1280px; margin:0 auto; padding:16px max(16px, env(safe-area-inset-right)) 24px max(16px, env(safe-area-inset-left)); }
  a { color:#8fb4ff; }
  header { display:flex; flex-wrap:wrap; align-items:baseline; justify-content:space-between; gap:4px 16px; margin-bottom:12px; }
  h1 { font-size:20px; margin:0; } h1 span { color:var(--brand); }
  h2 { font-size:18px; margin:0 0 4px; overflow-wrap:anywhere; }
  /* minmax(0,...): an auto column grows to its widest content (the poster grid) and runs off a phone screen */
  .layout { display:grid; gap:14px; grid-template-columns:minmax(0,1fr); }
  .layout > div { min-width:0; }
  .panel { background:var(--panel); border:1px solid var(--line); border-radius:12px; padding:14px; min-width:0; }
  .layout .panel + .panel { margin-top:14px; }
  .row { display:flex; flex-wrap:wrap; gap:8px; align-items:center; }
  input, select, button { font:inherit; color:var(--text); background:var(--field); border:1px solid var(--line); border-radius:8px; padding:8px 12px; min-height:42px; }
  input { min-width:0; } input:focus, select:focus { outline:2px solid var(--brand); outline-offset:-1px; }
  button { cursor:pointer; background:var(--brand); border-color:var(--brand); font-weight:600; touch-action:manipulation; }
  button.ghost { background:transparent; border-color:var(--line); font-weight:500; }
  button:focus-visible { outline:2px solid #fff; outline-offset:2px; }
  button[aria-pressed="true"] { border-color:var(--brand); background:rgba(255,45,85,.16); }
  button:disabled { opacity:.55; cursor:progress; }
  .keyrow { display:flex; gap:8px; }
  .keyrow input { flex:1; font-family:ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }
  .search { display:grid; gap:8px; grid-template-columns:auto minmax(0,1fr) auto; }
  .meta { display:flex; flex-wrap:wrap; gap:2px 14px; margin:10px 0 0; }
  .muted { color:var(--muted); font-size:13px; } .env { font-weight:700; color:var(--text); }
  .ok { color:var(--ok); } .err { color:var(--err); }
  .status { overflow-wrap:anywhere; min-height:1.5em; }
  .grid { display:grid; grid-template-columns:repeat(auto-fill,minmax(140px,1fr)); gap:10px; margin-top:12px; }
  .card { background:var(--field); border:1px solid var(--line); border-radius:10px; overflow:hidden; text-align:left; padding:0; font-weight:400; min-height:0; display:flex; flex-direction:column; }
  .card img, .card .ph { width:100%; aspect-ratio:2/3; object-fit:cover; display:block; background:#1b2030; }
  .card .ph { display:grid; place-items:center; font-size:32px; font-weight:700; color:var(--muted); }
  .card span { padding:6px 8px; font-size:13px; overflow-wrap:anywhere; }
  .card:hover { border-color:#3a4260; }
  .more { margin-top:12px; }
  .seasons { margin-top:8px; }
  .episodes { max-height:340px; overflow:auto; margin-top:8px; overscroll-behavior:contain; }
  .ep { display:block; width:100%; text-align:left; margin:4px 0; background:var(--field); border-color:var(--line); font-weight:400; }
  .sources { margin-top:10px; }
  .download { margin-top:12px; padding-top:12px; border-top:1px solid var(--line); }
  .download ul { list-style:none; margin:8px 0 0; padding:0; display:grid; gap:6px; }
  .download li a { display:inline-block; overflow-wrap:anywhere; }
  #dl-all { margin-top:10px; }
  .beta { display:inline-block; margin-left:6px; padding:0 7px; border:1px solid var(--brand); border-radius:999px; color:var(--brand); font-size:11px; font-weight:700; letter-spacing:.05em; text-transform:uppercase; vertical-align:middle; }
  video { display:block; width:100%; aspect-ratio:16/9; max-height:70vh; background:#000; border-radius:10px; margin-top:10px; }
  pre { background:#05070b; border:1px solid var(--line); border-radius:10px; padding:10px; overflow:auto; max-height:60vh; font-size:12px; margin:10px 0 0; tab-size:2; }
  .spacer { flex:1; }
  @media (min-width: 980px) {
    .layout { grid-template-columns:minmax(0,1fr) minmax(0,1.2fr); align-items:start; }
    .layout .panel + .panel { margin-top:14px; }
  }
  @media (max-width: 560px) {
    main { padding-top:12px; }
    .panel { padding:12px; border-radius:10px; }
    h1 { font-size:18px; }
    .search { grid-template-columns:minmax(0,1fr) auto; }
    .search select { grid-column:1 / -1; }
    .grid { grid-template-columns:repeat(auto-fill,minmax(104px,1fr)); gap:8px; }
    .episodes { max-height:50vh; }
  }
</style></head>
<body><main>
  <header>
    <h1>StreamyKe <span>API tester</span></h1>
    <a class="muted" href="__API_HOST__/docs/" target="_blank" rel="noopener">API reference</a>
  </header>

  <section class="panel" aria-label="API key">
    <div class="keyrow">
      <input id="key" type="password" placeholder="Paste an API key: test_... (sandbox) or sk_live_... (production)" autocomplete="off" autocapitalize="off" autocorrect="off" spellcheck="false" aria-label="API key">
      <button class="ghost" type="button" id="show" aria-pressed="false">Show</button>
    </div>
    <p class="muted meta">
      <span>Environment: <span class="env" id="env">none</span></span>
      <span>Requests left: <span class="env" id="left">-</span></span>
      <span id="expires-wrap" hidden>Allowance ends: <span id="expires"></span></span>
      <span id="grace-wrap" hidden class="err">Grace requests used: <span id="grace"></span></span>
      <span>The key stays in this page and on this computer.</span>
    </p>
    <p class="muted meta">This calls the real, live API (<span>__API_HOST__</span>) with your key: what you see here is exactly what your own code gets, and every call counts like one from your code.</p>
  </section>

  <div class="layout">
    <div>
      <section class="panel" aria-label="Search">
        <form class="search" id="search-form">
          <select id="kind" aria-label="Kind"><option value="movies">Movies</option><option value="shows">TV shows</option></select>
          <input id="q" type="search" placeholder="Search by name, or leave empty to browse" aria-label="Search" enterkeyhint="search">
          <button id="go" type="submit" class="req">Search</button>
        </form>
        <p id="count" class="muted" hidden></p>
        <div id="results" class="grid"></div>
        <button id="more" type="button" class="ghost more req" hidden>Load more</button>
      </section>
    </div>

    <div>
      <section class="panel" id="detail" hidden aria-live="polite">
        <h2 id="dtitle"></h2>
        <p id="dsub" class="muted" style="margin:0"></p>
        <div id="seasons" class="row seasons"></div>
        <div id="episodes" class="episodes"></div>
        <div id="sources" class="row sources"></div>
        <video id="player" controls controlslist="nodownload" playsinline preload="metadata" oncontextmenu="return false"></video>
        <p id="playnote" class="muted status" role="status"></p>
        <div id="download" class="download" hidden>
          <div class="row"><strong>Download the file</strong><span class="beta">Beta</span><span class="spacer"></span><button id="dl-go" type="button" class="ghost req">Get download links (1 request)</button></div>
          <p id="dl-note" class="muted status"></p>
          <ul id="dl-links"></ul>
          <button id="dl-all" type="button" hidden>Download everything</button>
        </div>
      </section>

      <section class="panel" aria-label="Last response">
        <div class="row"><strong>Last response</strong><span class="spacer"></span><button id="copy" type="button" class="ghost" disabled>Copy JSON</button></div>
        <p id="status" class="muted status" role="status"></p>
        <pre id="raw" tabindex="0">Nothing yet. Paste a key, then search.</pre>
      </section>
    </div>
  </div>
</main>
<script src="https://cdn.jsdelivr.net/npm/hls.js@1.5.17/dist/hls.min.js" crossorigin="anonymous"></script>
<script>
"use strict";
const $ = (id) => document.getElementById(id);
const enc = encodeURIComponent;
const HLS_TYPE = "application/vnd.apple.mpegurl";

const state = { env: null, kind: "movies", next: null, shown: 0, busy: 0, show: null };
let hls = null;
let playGen = 0;  // bumped by stop(): late callbacks from an earlier video are ignored

// ---- key and environment ------------------------------------------------
function key() { return $("key").value.trim().replace(/^Bearer\s+/i, ""); }
function base() {
  const k = key();
  if (k.startsWith("test_")) return "/api/sandbox/v1";
  if (k.startsWith("sk_live_")) return "/api/developers/v1";
  return null;
}
function paintEnv() {
  const b = base();
  $("env").textContent = b ? (b.includes("sandbox") ? "Sandbox" : "Production")
    : (key() ? "not a StreamyKe key (expected test_... or sk_live_...)" : "paste a key");
  if (b !== state.env) {  // other environment: earlier links would only answer 401
    state.env = b; state.next = null;
    $("results").replaceChildren(); $("more").hidden = true; $("count").hidden = true;
    $("left").textContent = "-"; $("expires-wrap").hidden = true; $("grace-wrap").hidden = true;
    closeDetail();
  }
}
$("key").addEventListener("input", paintEnv);
$("show").addEventListener("click", () => {
  const k = $("key"), showing = k.type === "password";
  k.type = showing ? "text" : "password";
  $("show").textContent = showing ? "Hide" : "Show";
  $("show").setAttribute("aria-pressed", String(showing));
});

// ---- calling the API (through this computer's little server) -------------
function toLocal(pathOrUrl) {
  if (/^https?:\/\//i.test(pathOrUrl)) { const u = new URL(pathOrUrl); return u.pathname + u.search; }
  return pathOrUrl.startsWith("/api/") ? pathOrUrl : base() + pathOrUrl;
}
function setBusy(on) {
  state.busy += on ? 1 : -1;
  document.querySelectorAll(".req").forEach((b) => { b.disabled = state.busy > 0; });
  document.body.setAttribute("aria-busy", String(state.busy > 0));
}
function paintStatus(code, ok, text) {
  const s = $("status"); s.replaceChildren();
  if (code !== null) {
    const c = document.createElement("span");
    c.className = ok ? "ok" : "err"; c.textContent = code;
    s.append(c, " ");
  }
  s.append(text);
}
function paintQuota(headers) {
  const left = headers.get("X-Developer-Requests-Remaining");
  if (left !== null) $("left").textContent = left;
  const expires = headers.get("X-Developer-Quota-Expires");
  if (expires) {
    const d = new Date(expires);
    $("expires").textContent = isNaN(d) ? expires : d.toLocaleString();
    $("expires-wrap").hidden = false;
  }
  const grace = headers.get("X-Developer-Grace-Requests-Used");
  $("grace-wrap").hidden = grace === null;
  if (grace !== null) $("grace").textContent = grace;
}
function showRaw(text, isJson) {
  $("raw").textContent = text;
  $("copy").disabled = !isJson;
}

// Answers the parsed JSON, or null after showing what went wrong.
async function api(pathOrUrl) {
  if (!base()) {
    paintStatus(null, false, "");
    showRaw(key() ? "That is not a StreamyKe key. Sandbox keys start with test_, production keys with sk_live_."
                  : "Paste a test_... or sk_live_... key first.", false);
    $("key").focus();
    return null;
  }
  const path = toLocal(pathOrUrl);
  paintStatus(null, true, "Waiting for GET " + path + " ...");
  setBusy(true);
  const started = performance.now();
  let res, text;
  try {
    res = await fetch(path, { headers: { Authorization: "Bearer " + key(), Accept: "application/json" }, cache: "no-store" });
    text = await res.text();
  } catch (e) {
    paintStatus("offline", false, " GET " + path);
    showRaw("The tester's local server did not answer. Is it still running? Start it again, then reload this page.", false);
    return null;
  } finally {
    setBusy(false);
  }
  let data = null; try { data = JSON.parse(text); } catch (e) { /* not JSON */ }
  paintStatus(String(res.status), res.ok, " GET " + path + "  (" + Math.round(performance.now() - started) + " ms)");
  showRaw(data !== null ? JSON.stringify(data, null, 2) : (text || "(empty body)"), data !== null);
  paintQuota(res.headers);
  return res.ok ? data : null;
}

$("copy").addEventListener("click", async () => {
  const b = $("copy");
  try { await navigator.clipboard.writeText($("raw").textContent); b.textContent = "Copied"; }
  catch (e) { getSelection().selectAllChildren($("raw")); b.textContent = "Press Ctrl+C"; }
  setTimeout(() => { b.textContent = "Copy JSON"; }, 1500);
});

// ---- search --------------------------------------------------------------
function card(t, kind) {
  const b = document.createElement("button");
  b.type = "button"; b.className = "card req";
  const label = t.title + (t.release_year ? " (" + t.release_year + ")" : "");
  const placeholder = () => {
    const ph = document.createElement("div");
    ph.className = "ph"; ph.textContent = (t.title || "?").trim().charAt(0).toUpperCase();
    return ph;
  };
  if (t.poster) {
    const img = document.createElement("img");
    img.alt = ""; img.loading = "lazy"; img.decoding = "async"; img.src = t.poster;
    img.addEventListener("error", () => img.replaceWith(placeholder()), { once: true });
    b.append(img);
  } else {
    b.append(placeholder());
  }
  const span = document.createElement("span"); span.textContent = label; b.append(span);
  b.addEventListener("click", () => (kind === "movies" ? openMovie(t) : openShow(t)));
  return b;
}

async function search(more) {
  if (state.busy) return;
  const kind = more ? state.kind : $("kind").value;
  const q = $("q").value.trim();
  const data = await api(more ? state.next : "/" + kind + "/?page_size=24" + (q ? "&q=" + enc(q) : ""));
  if (!data) return;
  const results = data.results || [];
  if (!more) { $("results").replaceChildren(); state.shown = 0; }
  state.kind = kind; state.next = data.next || null; state.shown += results.length;
  const frag = document.createDocumentFragment();
  results.forEach((t) => frag.append(card(t, kind)));
  $("results").append(frag);
  $("count").hidden = false;
  $("count").textContent = state.shown ? "Showing " + state.shown + " of " + data.count + "." : "Nothing found.";
  $("more").hidden = !state.next;
}
$("search-form").addEventListener("submit", (e) => { e.preventDefault(); search(false); });
$("more").addEventListener("click", () => search(true));

// ---- detail: movie, show, season, episode ---------------------------------
function closeDetail() { stop(); $("detail").hidden = true; state.show = null; }
function openDetail(title, subtitle) {
  stop();
  $("detail").hidden = false;
  $("dtitle").textContent = title; $("dsub").textContent = subtitle || "";
  $("seasons").replaceChildren(); $("episodes").replaceChildren(); $("sources").replaceChildren();
  $("playnote").textContent = ""; resetDownload();
  // On a phone the panel opens below the results: bring it into view.
  const top = $("detail").getBoundingClientRect().top;
  if (top < 0 || top > innerHeight * 0.6) {
    const smooth = !matchMedia("(prefers-reduced-motion: reduce)").matches;
    $("detail").scrollIntoView({ behavior: smooth ? "smooth" : "auto", block: "start" });
  }
}
function pressed(container, button) {
  container.querySelectorAll("button").forEach((b) => b.setAttribute("aria-pressed", String(b === button)));
}
const year = (t) => (t.release_year ? " (" + t.release_year + ")" : "");

async function openMovie(t) {
  if (state.busy) return;
  const m = await api("/movies/" + enc(t.code) + "/");
  if (!m) return;
  openDetail(m.title + year(m), "Movie");
  offer(m);
}

async function openShow(t) {
  if (state.busy) return;
  const s = await api("/shows/" + enc(t.code) + "/");
  if (!s) return;
  state.show = s;
  openDetail(s.title + year(s), "TV show: choose a season, then an episode.");
  const seasons = s.seasons || [];
  if (!seasons.length) { $("seasons").textContent = "No seasons with episodes yet."; $("seasons").className = "row seasons muted"; return; }
  $("seasons").className = "row seasons";
  for (const season of seasons) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "ghost req"; b.setAttribute("aria-pressed", "false");
    b.textContent = season.display_title || ("Season " + season.season_number);
    b.addEventListener("click", () => openSeason(season, b));
    $("seasons").append(b);
  }
}

async function openSeason(season, button) {
  if (state.busy) return;
  // Every page of the season, 100 at a time (one request per page).
  const first = new URL(season.episodes_url);
  first.searchParams.set("page_size", "100");
  let url = first.href, episodes = [], pages = 0;
  while (url && pages < 20) {
    const data = await api(url);
    if (!data) return;
    episodes = episodes.concat(data.results || []);
    url = data.next; pages += 1;
  }
  pressed($("seasons"), button);
  stop(); $("sources").replaceChildren(); $("playnote").textContent = ""; resetDownload();
  const box = $("episodes"); box.replaceChildren();
  if (!episodes.length) { box.textContent = "No episodes in this season yet."; return; }
  const frag = document.createDocumentFragment();
  for (const ep of episodes) {
    const b = document.createElement("button");
    b.type = "button"; b.className = "ep req"; b.setAttribute("aria-pressed", "false");
    b.textContent = "E" + ep.episode_number + " · " + ep.title + (ep.duration ? " · " + ep.duration + " min" : "");
    b.addEventListener("click", () => openEpisode(ep, b));
    frag.append(b);
  }
  box.append(frag); box.scrollTop = 0;
}

async function openEpisode(ep, button) {
  if (state.busy) return;
  const d = await api(ep.url);  // the list has no video links; the detail does
  if (!d) return;
  pressed($("episodes"), button);
  $("dsub").textContent = (state.show ? state.show.title + " · " : "") +
    "S" + d.season_number + " E" + d.episode_number + " · " + d.title;
  offer(d);
}

// ---- playback -------------------------------------------------------------
function note(text, isError) { const n = $("playnote"); n.textContent = text; n.className = "status " + (isError ? "err" : "muted"); }

function offer(item) {
  offerDownload(item);
  const box = $("sources"); box.replaceChildren(); stop();
  const sources = item.video_sources || [];
  if (!sources.length) { note("No video_sources in this response.", false); return; }
  sources.forEach((src) => {
    const b = document.createElement("button");
    b.type = "button"; b.className = "ghost"; b.setAttribute("aria-pressed", "false");
    b.textContent = src.kind + " · " + src.label + (src.height ? " " + src.height + "p" : "");
    b.addEventListener("click", () => play(src, item.subtitles || [], b));
    box.append(b);
  });
  play(sources[0], item.subtitles || [], box.firstChild);
}

// ---- direct download (Beta) -----------------------------------------------
// Sandbox keys download the sandbox titles, production keys any title: the
// detail's download_url already points at the right route for the key.
let downloadItem = null;
let downloadFiles = [];
function resetDownload() {
  downloadItem = null; downloadFiles = [];
  $("download").hidden = true; $("dl-links").replaceChildren(); $("dl-note").textContent = "";
  $("dl-all").hidden = true;
}
function sizeLabel(bytes) {
  if (!bytes) return "";
  const units = ["bytes", "KB", "MB", "GB", "TB"];
  let n = bytes, i = 0;
  while (n >= 1024 && i < units.length - 1) { n /= 1024; i += 1; }
  return (i ? n.toFixed(1) : n) + " " + units[i];
}
function offerDownload(item) {
  resetDownload();
  if (!("downloadable" in item)) return;  // an API from before downloads existed
  downloadItem = item;
  $("download").hidden = false;
  const sandbox = (base() || "").includes("sandbox");
  $("dl-go").hidden = !item.downloadable;
  if (!item.downloadable) {
    $("dl-note").textContent = "This title streams as HLS only, so it has no single file to download. Stream it above.";
  } else {
    $("dl-note").textContent = "Saves the video file under the title's name, and its subtitles named to match." +
      (sandbox ? " On the sandbox this comes out of your free daily allowance." : "");
  }
}
function dlLink(href, text, size) {
  const li = document.createElement("li");
  const a = document.createElement("a");
  a.href = href; a.rel = "noopener noreferrer"; a.textContent = text;
  li.append(a);
  if (size) li.append(" ", Object.assign(document.createElement("span"), { className: "muted", textContent: size }));
  return li;
}
$("dl-go").addEventListener("click", async () => {
  if (state.busy || !downloadItem || !downloadItem.download_url) return;
  const item = downloadItem;
  const d = await api(item.download_url);
  if (!d || item !== downloadItem) return;  // failed, or another title was opened meanwhile
  const list = $("dl-links"); list.replaceChildren();
  downloadFiles = [d.file.url];
  list.append(dlLink(d.file.url, "Video: " + d.file.filename, sizeLabel(d.file.size)));
  for (const sub of d.subtitles || []) {
    // Through this server, which saves it under its name wherever it is hosted.
    const href = "/vtt?u=" + enc(sub.url) + "&name=" + enc(sub.filename);
    downloadFiles.push(href);
    list.append(dlLink(href, "Subtitles (" + (sub.label || sub.language) + "): " + sub.filename, ""));
  }
  const subs = downloadFiles.length - 1;
  const all = $("dl-all");
  all.textContent = subs ? "Download everything (video + " + subs + " subtitle" + (subs === 1 ? "" : "s") + ")" : "Download the video";
  all.hidden = false;
  const until = new Date(d.expires_at);
  $("dl-note").textContent = "Click a file to save it, or download everything at once. The links work until " +
    (isNaN(until) ? d.expires_at : until.toLocaleString()) + "; pausing and resuming work. Get new links after that.";
});
// Saves every file the way your own code would: each link already names its
// file (Content-Disposition), so the browser keeps the title's name. Spaced
// out, because browsers drop downloads started all at once. No API request:
// the links are already paid for.
$("dl-all").addEventListener("click", () => {
  downloadFiles.forEach((href, i) => {
    setTimeout(() => {
      const a = document.createElement("a");
      a.href = href; a.rel = "noopener noreferrer"; a.download = "";
      document.body.append(a); a.click(); a.remove();
    }, i * 700);
  });
  if (downloadFiles.length > 1) {
    $("dl-note").textContent = "Saving " + downloadFiles.length + " files. If your browser asks whether this page may download several files, allow it.";
  }
});

function stop() {
  playGen += 1;
  if (hls) { hls.destroy(); hls = null; }
  const v = $("player");
  v.pause(); v.removeAttribute("src");
  v.querySelectorAll("track").forEach((t) => t.remove());
  v.load();
}

const lang = (code) => String(code || "").toLowerCase().split(/[-_]/)[0];

// The API's subtitles, through this server (browsers need that for <track>).
// Languages the HLS stream already carries are skipped, or each would show
// twice in the captions menu and two could display at once.
function addTracks(subtitles, skip) {
  const v = $("player");
  let shown = false;
  for (const s of subtitles) {
    if (!s.src || skip.has(lang(s.language))) continue;
    const t = document.createElement("track");
    t.kind = "subtitles"; t.label = s.label || s.language; t.srclang = s.language || "";
    t.src = "/vtt?u=" + enc(s.src);
    v.append(t);
    if (s.default && !shown) { t.default = true; t.track.mode = "showing"; shown = true; }
  }
}

function play(src, subtitles, button) {
  stop();
  const gen = playGen;
  pressed($("sources"), button);
  note("", false);
  const v = $("player");
  if (src.kind === "hls" && !v.canPlayType(HLS_TYPE)) {
    if (!(window.Hls && Hls.isSupported())) {
      note("This browser needs hls.js to play HLS and it did not load (offline, or blocked by an extension). Try a progressive source, or Safari.", true);
      return;
    }
    hls = new Hls();
    let recovered = false;
    hls.on(Hls.Events.MANIFEST_PARSED, (_e, data) => {
      if (gen !== playGen) return;
      const carried = (data && data.subtitleTracks) || hls.subtitleTracks || [];
      addTracks(subtitles, new Set(carried.map((t) => lang(t.lang))));
    });
    hls.on(Hls.Events.ERROR, (_e, d) => {
      if (gen !== playGen || !d.fatal) return;
      if (d.type === Hls.ErrorTypes.MEDIA_ERROR && !recovered) { recovered = true; hls.recoverMediaError(); return; }
      const code = d.response && d.response.code ? " (HTTP " + d.response.code + ")" : "";
      note("HLS error: " + d.details + code + ". Links expire: if this title was opened a while ago, open it again.", true);
      hls.destroy(); hls = null;
    });
    hls.loadSource(src.url);
    hls.attachMedia(v);
  } else if (src.kind === "hls") {  // Safari and iOS play HLS themselves
    v.addEventListener("loadedmetadata", () => {
      if (gen !== playGen) return;
      addTracks(subtitles, new Set(Array.from(v.textTracks).map((t) => lang(t.language))));
    }, { once: true });
    v.src = src.url;
  } else {
    addTracks(subtitles, new Set());
    v.src = src.url;
  }
  v.play().catch(() => {});  // autoplay refused: the controls still work
}

$("player").addEventListener("error", () => {
  const v = $("player");
  if (hls || !v.currentSrc || !v.error) return;  // hls.js reports its own errors
  const why = { 1: "aborted", 2: "network error", 3: "the browser could not decode it",
                4: "the format is not supported here, or the link has expired" }[v.error.code] || "unknown error";
  note("Playback failed: " + why + ".", true);
});

paintEnv();
</script>
</body></html>
"""

PAGE_BYTES = PAGE.replace("__API_HOST__", API_HOST).encode("utf-8")

_context_lock = threading.Lock()
_tls_context = ssl.create_default_context()


def _certifi_context():
    try:
        import certifi
    except ImportError:
        return None
    return ssl.create_default_context(cafile=certifi.where())


def _open(request):
    """urlopen, falling back to certifi's CA bundle when the system's fails.

    python.org's macOS Python has no CA certificates until "Install
    Certificates.command" is run, and every call then failed. A failed
    certificate check happens before the request is sent, so retrying it
    never costs a second request against the quota.
    """
    global _tls_context
    try:
        return urllib.request.urlopen(request, timeout=TIMEOUT, context=_tls_context)
    except urllib.error.URLError as error:
        if not isinstance(error.reason, ssl.SSLCertVerificationError):
            raise
        fallback = _certifi_context()
        if fallback is None:
            raise
        with _context_lock:
            _tls_context = fallback
        return urllib.request.urlopen(request, timeout=TIMEOUT, context=fallback)


def _unreachable(error):
    reason = getattr(error, "reason", error)
    if isinstance(reason, ssl.SSLCertVerificationError):
        return CERTIFICATE_HINT
    if isinstance(reason, (socket.timeout, TimeoutError)):
        return "The API did not answer within %d seconds. Try again." % TIMEOUT
    if isinstance(reason, socket.gaierror):
        return "Could not look up %s. Check this computer's internet connection." % (
            urllib.parse.urlsplit(API_HOST).hostname
        )
    return "Could not reach the API: %s" % (reason or error.__class__.__name__)


def _attachment(name):
    """Content-Disposition saving as ``name``; accents kept for modern browsers."""
    import unicodedata

    name = "".join(ch for ch in name if ch >= " " and ch not in '\\/"')[:200] or "subtitles.vtt"
    plain = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode() or "subtitles.vtt"
    return "attachment; filename=\"%s\"; filename*=UTF-8''%s" % (
        plain, urllib.parse.quote(name, safe="")
    )


def _subtitle_host_allowed(host):
    return any(host == allowed or host.endswith("." + allowed) for allowed in SUBTITLE_HOSTS)


class Handler(BaseHTTPRequestHandler):
    server_version = "StreamyKeAPITester"
    sys_version = ""

    def log_message(self, fmt, *args):  # quiet: no request lines, and never the key
        pass

    def _send(self, status, body, content_type, extra=None):
        try:
            self.send_response(status)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Content-Type-Options", "nosniff")
            for name, value in (extra or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass  # the page moved on (closed tab, next video); nothing to tell it

    def _send_json(self, status, payload):
        self._send(status, json.dumps(payload).encode("utf-8"), "application/json")

    def do_GET(self):
        # Only answer pages opened as 127.0.0.1 or localhost: a web page that
        # points another name at this computer (DNS rebinding) gets nothing.
        host = (self.headers.get("Host") or "").lower()
        if host not in self.server.allowed_hosts:
            return self._send(
                403,
                b"Open http://127.0.0.1:%d/ instead." % self.server.server_address[1],
                "text/plain; charset=utf-8",
            )
        path = urllib.parse.urlsplit(self.path).path
        if path in ("/", "/index.html"):
            return self._send(200, PAGE_BYTES, "text/html; charset=utf-8")
        if path.startswith(API_PREFIXES):
            return self._forward_api()
        if path == "/vtt":
            return self._forward_subtitle()
        if path == "/favicon.ico":
            return self._send(204, b"", "image/x-icon")
        return self._send(404, b"Not found", "text/plain; charset=utf-8")

    def _forward_api(self):
        request = urllib.request.Request(
            API_HOST + self.path,
            headers={
                "Authorization": self.headers.get("Authorization", ""),
                "Accept": "application/json",
                "User-Agent": USER_AGENT,
            },
        )
        try:
            with _open(request) as response:
                status, body, headers = response.status, response.read(), response.headers
        except urllib.error.HTTPError as error:  # 4xx/5xx: pass the API's own answer on
            status, headers = error.code, error.headers
            try:
                body = error.read()
            except (OSError, http.client.HTTPException):
                body = b""
        except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError) as error:
            return self._send_json(502, {"detail": _unreachable(error)})
        extra = {name: headers[name] for name in QUOTA_HEADERS if headers.get(name)}
        self._send(status, body, headers.get("Content-Type", "application/json"), extra)

    def _forward_subtitle(self):
        query = urllib.parse.parse_qs(urllib.parse.urlsplit(self.path).query)
        url = (query.get("u") or [""])[0]
        parts = urllib.parse.urlsplit(url)
        if parts.scheme != "https" or not _subtitle_host_allowed((parts.hostname or "").lower()):
            return self._send(400, b"Not a StreamyKe subtitle link", "text/plain; charset=utf-8")
        request = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with _open(request) as response:
                body = response.read(MAX_SUBTITLE_BYTES + 1)
        except (urllib.error.URLError, OSError, http.client.HTTPException, ValueError):
            body = None
        if body is None or len(body) > MAX_SUBTITLE_BYTES:
            # An empty but valid file: the video still plays, without this track.
            return self._send(502, b"WEBVTT\n\n", "text/vtt; charset=utf-8")
        extra = None
        name = (query.get("name") or [""])[0]
        if name:  # a subtitle download: save it under the name the API gave
            extra = {"Content-Disposition": _attachment(name)}
        self._send(200, body, "text/vtt; charset=utf-8", extra)


class TesterServer(ThreadingHTTPServer):
    daemon_threads = True
    # On Windows SO_REUSEADDR lets a second server bind a port that is already
    # serving, and the two then split the requests between them. Elsewhere it
    # only skips the wait after a restart, so keep it there.
    allow_reuse_address = sys.platform != "win32"

    def server_bind(self):
        if hasattr(socket, "SO_EXCLUSIVEADDRUSE"):  # Windows: this port is ours alone
            self.socket.setsockopt(socket.SOL_SOCKET, socket.SO_EXCLUSIVEADDRUSE, 1)
        # HTTPServer.server_bind also does a reverse DNS lookup of the address,
        # which takes seconds on some networks; nothing here needs it.
        socketserver.TCPServer.server_bind(self)
        host, port = self.server_address[:2]
        self.server_name, self.server_port = host, port
        self.allowed_hosts = {"127.0.0.1:%d" % port, "localhost:%d" % port}


def _bind(first_port):
    last_error = None
    for port in range(first_port, first_port + PORT_ATTEMPTS):
        try:
            return TesterServer(("127.0.0.1", port), Handler)
        except OSError as error:  # in use (or not allowed): try the next one
            last_error = error
    sys.exit(
        "Could not use ports %d-%d (%s). Close the other program, or pass "
        "--port with a free port." % (first_port, first_port + PORT_ATTEMPTS - 1, last_error)
    )


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Try the StreamyKe Developer API in your browser with your own key."
    )
    parser.add_argument(
        "--port", type=int, default=DEFAULT_PORT,
        help="first port to try (default %d; the next %d are tried if it is busy)"
        % (DEFAULT_PORT, PORT_ATTEMPTS - 1),
    )
    parser.add_argument(
        "--no-browser", action="store_true", help="do not open the page in a browser"
    )
    args = parser.parse_args(argv)
    if not 1 <= args.port <= 65535 - PORT_ATTEMPTS:
        parser.error("--port must be between 1 and %d" % (65535 - PORT_ATTEMPTS))

    server = _bind(args.port)
    url = "http://127.0.0.1:%d/" % server.server_address[1]
    # flush: when the output is piped (an IDE, a launcher) it is buffered and
    # the address would not show until the tester stopped.
    print("StreamyKe API tester running at %s" % url, flush=True)
    print("Paste your key in the page. Press Ctrl+C here to stop.", flush=True)
    if not args.no_browser:
        # In a thread: a terminal browser (lynx, w3m) would otherwise block here.
        threading.Thread(target=webbrowser.open, args=(url,), daemon=True).start()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nStopped.")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
