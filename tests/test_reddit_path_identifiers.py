"""The post identifier read from what the caller gives, validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.reddit.client import RedditClient


@pytest.mark.parametrize("given", [
    "abc123", "t3_abc123", "https://reddit.com/r/x/comments/abc123/a_title/", "https://reddit.com/comments/abc123?sort=new"])
def test_the_post_is_read_by_its_identifier(monkeypatch, given):
    urls = []
    monkeypatch.setattr(RedditClient, "_get", lambda self, path, params=None: urls.append(path) or {})
    RedditClient(api_key="k").post(given)
    assert urls == ["/api/reddit/comments/abc123"]


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
def test_an_invalid_identifier_is_refused_before_a_request(monkeypatch, value):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))
    with pytest.raises(PathSegmentRefused):
        RedditClient(api_key="k").post(value)
