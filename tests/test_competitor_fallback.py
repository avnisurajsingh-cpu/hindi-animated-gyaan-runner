import io
import json
import unittest
import urllib.error
import urllib.parse
from unittest.mock import patch

from agents import CompetitorResearchAgent


class FakeResponse:
    def __init__(self, body):
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def read(self):
        return self.body


def rss_response(channel_id):
    video_id = "video_" + channel_id[-6:]
    xml = f"""<?xml version="1.0" encoding="UTF-8"?>
    <feed xmlns="http://www.w3.org/2005/Atom"
          xmlns:yt="http://www.youtube.com/xml/schemas/2015">
      <entry>
        <title>Hindi finance update {channel_id[-6:]}</title>
        <published>2026-12-14T10:00:00+00:00</published>
        <yt:videoId>{video_id}</yt:videoId>
      </entry>
    </feed>"""
    return FakeResponse(xml.encode("utf-8"))


class CompetitorDiscoveryFallbackTests(unittest.TestCase):
    def _run_with_discovery(self, discovery_response):
        def fake_open(request, timeout=15):
            url = request.full_url
            if "/youtube/v3/search?" in url:
                if isinstance(discovery_response, Exception):
                    raise discovery_response
                return discovery_response
            if "/feeds/videos.xml?" in url:
                channel_id = urllib.parse.parse_qs(
                    urllib.parse.urlparse(url).query
                )["channel_id"][0]
                return rss_response(channel_id)
            if "/youtube/v3/videos?" in url:
                raise urllib.error.HTTPError(
                    url, 403, "quota exhausted", {}, io.BytesIO(b"private")
                )
            raise AssertionError("Unexpected request endpoint")

        with patch.dict("os.environ", {
            "YOUTUBE_DATA_API_KEY": "test-api-key-must-not-leak",
            "COMPETITOR_CHANNEL_IDS": "",
        }):
            with patch("urllib.request.urlopen", side_effect=fake_open):
                return CompetitorResearchAgent().research()

    def test_api_discovery_http_failure_falls_back_to_free_rss_channels(self):
        error = urllib.error.HTTPError(
            "https://youtube.example/search?key=secret",
            403, "quota exhausted", {}, io.BytesIO(b"private")
        )
        result = self._run_with_discovery(error)
        self.assertEqual(result["source"], "rss_titles_dates_only")
        self.assertEqual(result["configured_channels"], 4)
        self.assertEqual(len(result["videos"]), 4)
        self.assertTrue(any("HTTP_403" in item for item in result["failures"]))
        self.assertTrue(all("test-api-key-must-not-leak" not in item for item in result["failures"]))

    def test_empty_api_discovery_result_falls_back_to_free_rss_channels(self):
        result = self._run_with_discovery(FakeResponse(json.dumps({"items": []}).encode()))
        self.assertEqual(result["source"], "rss_titles_dates_only")
        self.assertEqual(result["configured_channels"], 4)
        self.assertEqual(len(result["videos"]), 4)
        self.assertTrue(any("default public RSS channel set" in item for item in result["failures"]))


if __name__ == "__main__":
    unittest.main()
