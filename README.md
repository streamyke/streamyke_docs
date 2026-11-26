# StreamyKe Developer API tester

A one-file page for trying the Developer API with a real key: search, open a
movie or a show's season and episode, play the video the API returns, and see
the raw JSON and the requests left after every call.

```
python tools/api_tester/api_tester.py              # opens http://127.0.0.1:8787
python tools/api_tester/api_tester.py --no-browser # open it yourself
```

Standard-library Python only. Paste a `test_...` key for the sandbox or an
`sk_live_...` key for production.

It is a page plus a tiny local server rather than a plain `.html` file because
a browser blocks a page opened from disk from calling the API, and a key should
not live in a web page. The server listens on this computer only, forwards the
page's requests to `developers.streamyke.com`, and never stores or logs the key.
It also passes subtitle files through (browsers will not load them straight from
storage), and only for StreamyKe storage links.
