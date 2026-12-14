"""Bounded, retryable downloads for the pinned NCBI GEO inputs."""

import time
import urllib.error
import urllib.request
from http.client import IncompleteRead


def download(url, target, limit):
    """Start over on an interrupted transfer. The caller verifies the expected SHA-256."""
    for attempt in range(3):
        target.seek(0)
        target.truncate()
        try:
            with urllib.request.urlopen(url, timeout=90) as response:
                length = response.headers.get("Content-Length")
                while chunk := response.read(256 * 1024):
                    if target.tell() + len(chunk) > limit:
                        raise ValueError("Unexpected GEO file size")
                    target.write(chunk)
                if length and target.tell() != int(length):
                    raise IncompleteRead(b"")
                return
        except urllib.error.HTTPError as exc:
            exc.close()
            if exc.code not in {408, 429, 500, 502, 503, 504} or attempt == 2:
                raise
        except (TimeoutError, ConnectionError, urllib.error.URLError, IncompleteRead) as exc:
            if attempt == 2:
                raise OSError("GEO download interrupted. Retry or supply the pinned file offline.") from exc
        time.sleep(2 ** attempt)
