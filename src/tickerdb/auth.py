"""Get an API key without copying one: device login.

    import tickerdb
    tickerdb.login()        # prints a link; approve it in the browser; the key is saved

After that ``TickerDB()`` finds the key by itself. The key is kept in the file the TickerDB
setup guide names (``~/.config/tickerdb/config.json``, on Windows ``%APPDATA%\\tickerdb\\config.json``).
"""

from __future__ import annotations

import json
import os
import time
import webbrowser
from typing import Callable, Optional

from ._transport import DEFAULT_BASE_URL, config_path
from .client import TickerDB
from .exceptions import TickerDBError

__all__ = ["login", "save_api_key"]


def save_api_key(api_key: str) -> str:
    """Save a key where ``TickerDB()`` looks for it. Returns the file's path."""
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        existing = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(existing, dict):
            existing = {}
    except (OSError, ValueError):
        existing = {}
    existing["api_key"] = api_key
    # Created for the owner only: the file holds a secret.
    descriptor = os.open(str(path), os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(json.dumps(existing) + "\n")
    return str(path)


def login(
    client_name: str = "tickerdb-python",
    *,
    open_browser: bool = True,
    save: bool = True,
    base_url: str = DEFAULT_BASE_URL,
    show: Callable[[str], None] = print,
) -> str:
    """Sign in through the browser and get an API key (a free account is created if you have none).

    Prints a link, waits until you approve it, then saves the key and returns it.

    Args:
        client_name: The name the approval page shows.
        open_browser: Also open the link in the default browser.
        save: Save the key for ``TickerDB()`` to find.
        show: Where the link and the outcome are written (default: print).
    """
    with TickerDB(api_key="", base_url=base_url) as client:
        client.api_key = None
        client._http.headers.pop("Authorization", None)
        started = client.device_login_start(client_name=client_name)
        link = started.get("verification_uri_complete") or started["verification_uri"]
        show(f"Open this link to approve: {link}")
        show(f"Code: {started['user_code']}")
        if open_browser:
            try:
                webbrowser.open(link)
            except Exception:  # noqa: BLE001 - a missing browser must not stop the login
                pass
        interval = float(started.get("interval", 5))
        deadline = time.monotonic() + float(started.get("expires_in", 900))
        api_key: Optional[str] = None
        while time.monotonic() < deadline:
            time.sleep(interval)
            try:
                api_key = client.device_login_poll(started["device_code"])["api_key"]
                break
            except TickerDBError as error:
                if error.error_type == "authorization_pending":
                    continue
                if error.error_type == "slow_down":
                    interval = float(error.details.get("interval", interval + 5))
                    continue
                raise
    if not api_key:
        raise TimeoutError("The login link expired before it was approved. Run tickerdb.login() again.")
    if save:
        show(f"Signed in. Key saved to {save_api_key(api_key)}")
    else:
        show("Signed in.")
    return api_key
