"""Start the Stock Analyser web app and open it in your browser."""
from __future__ import annotations

import threading
import webbrowser

import uvicorn

HOST = "127.0.0.1"
PORT = 8000
URL = f"http://{HOST}:{PORT}"


def _open_browser() -> None:
    webbrowser.open(URL)


if __name__ == "__main__":
    threading.Timer(1.5, _open_browser).start()
    print(f"Stock Analyser running at {URL}  (press Ctrl+C to stop)")
    uvicorn.run("app:app", host=HOST, port=PORT, reload=False)
