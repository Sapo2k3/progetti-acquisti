"""Avvio: python app.py  ->  http://localhost:8000"""
from __future__ import annotations

import logging
import threading
import webbrowser

import uvicorn

from progetti_acquisti.config import load_env
from progetti_acquisti.web import create_app

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-7s %(name)s: %(message)s",
    datefmt="%H:%M:%S",
)

env = load_env()
app = create_app(env)


def main() -> None:
    url = f"http://localhost:{env.port}"
    logging.getLogger("app").info("Progetti & Acquisti su %s", url)
    threading.Timer(1.5, lambda: webbrowser.open(url)).start()
    uvicorn.run(app, host=env.host_bind, port=env.port, log_level="warning")


if __name__ == "__main__":
    main()
