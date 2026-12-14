"""No network is used in these transport tests."""

import io
import unittest
from unittest.mock import patch

from scripts.geo import download


def stream(data, length):
    result = io.BytesIO(data)
    result.headers = {"Content-Length": str(length)}
    return result


class DownloadTests(unittest.TestCase):
    @patch("scripts.geo.time.sleep")
    @patch("scripts.geo.urllib.request.urlopen")
    def test_truncated_data_is_discarded_on_retry(self, urlopen, sleep):
        urlopen.side_effect = [stream(b"partial", 20), TimeoutError(), stream(b"ok", 2)]
        target = io.BytesIO()
        download("https://example.org", target, 100)
        self.assertEqual(target.getvalue(), b"ok")
        self.assertEqual(sleep.call_count, 2)

    @patch("scripts.geo.urllib.request.urlopen")
    def test_size_limit_is_not_retried(self, urlopen):
        urlopen.return_value = stream(b"large", 5)
        with self.assertRaises(ValueError):
            download("https://example.org", io.BytesIO(), 4)
        self.assertEqual(urlopen.call_count, 1)
