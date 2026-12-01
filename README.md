# StreamyKe Developer API tester

Try the [StreamyKe Developer API](https://developers.streamyke.com/docs/) in
your browser with your own key. You can search the catalogue, open a movie or
a show's season and episode, play the video the API returns, and download a
title's video file and subtitles. After every call the tester shows the raw
JSON, the HTTP status and your remaining requests.

It talks to the **real, live API**, not a demo: every response is exactly what
your own code would get with the same key, and every call counts the same way.

It is one Python file with nothing to install.

## What you need

- **Python 3.8 or newer.** Check with `python3 --version` (macOS/Linux) or
  `py --version` (Windows). If you don't have it, get it from
  [python.org](https://www.python.org/downloads/). On Windows, tick
  **"Add python.exe to PATH"** in the installer.
- **An API key** from the
  [developer dashboard](https://developers.streamyke.com/developers/).
  A **sandbox** key (`test_...`) is free and works on the sample titles listed
  in the docs. A **production** key (`sk_live_...`) works on the whole
  catalogue.

## Run it

**macOS / Linux**

```bash
git clone https://github.com/streamyke/streamyke_docs.git
cd streamyke_docs
python3 api_tester/api_tester.py
```

**Windows (PowerShell or Command Prompt)**

```powershell
git clone https://github.com/streamyke/streamyke_docs.git
cd streamyke_docs
py api_tester\api_tester.py
```

No Git? [Download the ZIP](https://github.com/streamyke/streamyke_docs/archive/refs/heads/main.zip),
unzip it, open a terminal in the unzipped folder and run the same last line.
You only need the file `api_tester/api_tester.py`, so you can also download
just that file and run it from anywhere.

Your browser opens **http://127.0.0.1:8787**. Then:

1. Paste your key in the box at the top. The page shows whether it is a
   sandbox or a production key.
2. Choose **Movies** or **TV shows** and search by name. Leave the box
   empty to browse everything.
3. Click a title. A movie starts playing straight away. For a show, pick a
   season, then an episode.
4. If a title has more than one video source, switch between them with the
   source buttons.
5. Use **Download the file** under the player to get the title's download
   links, then **Download everything** to save the video and its subtitles
   (see below).
6. Watch **Last response** for the JSON, the status and timing of each call,
   and the requests you have left.

Press **Ctrl+C** in the terminal to stop the tester.

### Options

```text
--port 9000      use another port (if 8787 is busy, the next free one is used automatically)
--no-browser     don't open a browser; open the address it prints yourself
```

## Download a title's file (Beta)

You can download a title's actual video file and its subtitles, saved under
the title's name:

```text
Inception (2010).mp4
Inception (2010).en.vtt
Breaking Bad - S01E02 - Cat's in the Bag.mp4
```

Subtitles named like that load automatically in VLC, Plex, Kodi and most
players when they sit next to the video.

In the tester, open a movie or an episode and click **Get download links (1
request)** under the player. Then click **Download everything** to save the
video and all its subtitles at once, or click a single link. If the browser
asks whether the page may download several files, allow it.

- **Only titles stored as one file can be downloaded.** Titles streamed as
  HLS come in many small parts; the tester says so, and the API answers `409`
  `not_downloadable`. Every movie and episode detail has `downloadable`
  (`true`/`false`) and `download_url`, so check before you call.
- **Try it free with a sandbox key.** A sandbox key (`test_...`) downloads the
  sandbox sample titles from `/api/sandbox/v1/.../download/`, out of its free
  daily allowance. A production key downloads any title.
- The links last six hours. Pausing and resuming work; ask again for fresh
  links after that.
- This is a **beta**: the response may gain fields, and downloads can be
  paused for a while (`403` `downloads_disabled`).

From your own code:

```bash
# The links, as JSON
curl -H "Authorization: Bearer sk_live_YOUR_KEY" \
  "https://developers.streamyke.com/api/developers/v1/movies/tmdb:27205/download/"

# Or straight to the file, saved under its name
curl -LOJ -H "Authorization: Bearer sk_live_YOUR_KEY" \
  "https://developers.streamyke.com/api/developers/v1/movies/tmdb:27205/download/?redirect=1"
```

```python
import requests

API = "https://developers.streamyke.com/api/developers/v1"
KEY = "sk_live_YOUR_KEY"

links = requests.get(
    API + "/movies/tmdb:27205/download/",   # an episode: /episodes/{code}/download/
    headers={"Authorization": "Bearer " + KEY},
).json()

for item in [links["file"], *links["subtitles"]]:
    with requests.get(item["url"], stream=True) as response, open(item["filename"], "wb") as out:
        for chunk in response.iter_content(1 << 20):
            out.write(chunk)
```

The file links carry their own signature: don't send your API key to them.
Full details: [Direct downloads](https://developers.streamyke.com/docs/#downloads).

## What counts as a request

The tester calls the same API your own code would, so the same rules apply:

- Every search, title, season page and episode it opens is **one request**.
- Playing an **HLS** source loads playlists through the API. Each playlist
  costs one request: one for the master, and one per quality or subtitle
  track the player opens. The video segments themselves are free.
- Opening a movie or an episode starts its first video source right away.
- **Get download links** is one request (from the sandbox allowance with a
  sandbox key). Saving the files themselves is free.
- Sandbox requests come out of your free daily sandbox allowance and never
  touch a paid plan.

## Your key

- The key lives only in the open page. It is not saved anywhere, and it is
  gone when you close or reload the tab.
- The tester's small server listens on **this computer only**
  (`127.0.0.1`). It forwards the page's calls to
  `https://developers.streamyke.com` (only the `/api/developers/v1/` and
  `/api/sandbox/v1/` routes), and never logs or stores the key.
- It also fetches subtitle files for the player, because browsers won't load
  them straight from storage, and when you download a subtitle, so it is
  saved under its proper name. It does this only for StreamyKe storage links.
  Video files download straight from storage, not through the tester.

The tester is a page plus a local server, not a plain `.html` file, because a
browser blocks a page opened from disk from calling the API. A key should
never live in a web page you publish anyway: in your own product, call the
API from your server.

## Troubleshooting

| You see | Do this |
| --- | --- |
| `python3: command not found`, or Windows opens the Microsoft Store | Install Python from python.org (tick "Add python.exe to PATH" on Windows), then open a new terminal. On Windows try `py` instead of `python`. |
| "Python could not verify the API's HTTPS certificate" (common on macOS) | Open **Applications > Python 3.x** and run **Install Certificates.command**, or run `python3 -m pip install certifi`. Then start the tester again. |
| "Could not use ports 8787-8796" | Something else is using them. Close it, or run with `--port 9000`. |
| `401` with "Invalid sandbox API key" | A sandbox key only works on sandbox routes and a production key only on production ones. Check that you copied the whole key and that it hasn't been revoked. |
| `402` or `429` | Your plan has expired, or this period's (or today's sandbox) allowance is used up. Check the dashboard. |
| `404` on a sandbox title | The sandbox only serves the sample titles listed in the [docs](https://developers.streamyke.com/docs/#sandbox-catalogue). |
| HLS won't play in Chrome, Edge or Firefox | Those browsers play HLS through hls.js, which the page loads from a CDN. An ad blocker or an offline machine stops it. Try a `progressive` source, or Safari. |
| "Playback failed … link has expired" | Video links expire. Open the title again to get fresh ones. |
| No **Get download links** button | The title streams as HLS and has no single file. The panel says so. |
| **Download everything** saved only the video | Your browser blocked the extra downloads. Allow this page to download multiple files (an icon in the address bar), then click it again. |
| A download link stopped working | Download links last six hours. Click **Get download links** again. |
| "The tester's local server did not answer" | The terminal running the tester was closed. Start it again and reload the page. |

## Links

- API reference: https://developers.streamyke.com/docs/
- Developer dashboard (keys and plans): https://developers.streamyke.com/developers/
