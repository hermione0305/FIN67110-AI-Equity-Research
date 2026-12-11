# Isolated LSEG Workspace reader

The LSEG Data Library is isolated from the Desk environment because its
dependency constraints conflict with some CrewAI dependencies. From the repo
root, provision it with:

```bash
uv sync --project lseg_reader
```

The Desk passes `LSEG_APP_KEY` only to this subprocess. The reader opens an
explicit `desktop.workspace` session, obtains `TR.PriceClose` and `TR.Volume`,
and emits dated rows as JSON. It never writes the app key to a file or output.
Workspace must be signed in and its Data API Proxy must be available.
