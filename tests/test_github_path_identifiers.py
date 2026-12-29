"""Identifiers placed in a path are validated before a request."""
import pytest
import requests

from oto.tools.common.path_segment import PathSegmentRefused
from oto.tools.github.client import GitHubClient


@pytest.fixture(autouse=True)
def _no_request(monkeypatch):
    monkeypatch.setattr(requests.Session, "request", lambda *a, **k: pytest.fail("a request was sent"))


@pytest.mark.parametrize("value", ["..", ".", "", "a/b"])
@pytest.mark.parametrize("call", [
    lambda client, value: client.delete_workflow_run("octo", "hello", value),
    lambda client, value: client.remove_collaborator("octo", "hello", value),
    lambda client, value: client.delete_issue_comment("octo", value, 5),
])
def test_an_invalid_identifier_is_refused_before_a_request(call, value):
    with pytest.raises(PathSegmentRefused):
        call(GitHubClient(token="t"), value)


@pytest.mark.parametrize("path", ["..", ".", "", "/a", "a/", "a//b", "a/../b", "a/./b", "%2e%2e/a", "%252e%252e/a", "a\\b", "a\n"])
@pytest.mark.parametrize("call", [
    lambda client, path: client.delete_file("octo", "hello", path, "message", "sha"),
    lambda client, path: client.create_or_update_file("octo", "hello", path, "message", "text"),
])
def test_an_invalid_file_path_is_refused_before_a_request(call, path):
    with pytest.raises(PathSegmentRefused):
        call(GitHubClient(token="t"), path)


class _Answer:
    status_code, content, headers = 200, b"[]", {}

    def json(self):
        return []


@pytest.mark.parametrize("call, expected", [
    (lambda client: client.get_content("o", "r", "docs/100% sûr.md"), "/repos/o/r/contents/docs/100%25%20s%C3%BBr.md"),
    (lambda client: client.get_content("o", "r", ""), "/repos/o/r/contents/"),
    (lambda client: client.get_content("o", "r", "."), "/repos/o/r/contents/"),
    (lambda client: client.get_content("o", "r", "/docs/"), "/repos/o/r/contents/docs"),
    (lambda client: client.get_content("o", "r", "./docs/a.md"), "/repos/o/r/contents/docs/a.md"),
    (lambda client: client.get_branch("o", "r", "fix/x"), "/repos/o/r/branches/fix/x"),
    (lambda client: client.get_commit("o", "r", "fix/x"), "/repos/o/r/commits/fix/x"),
    (lambda client: client.compare_commits("o", "r", "main", "other:fix/x"), "/repos/o/r/compare/main...other%3Afix/x"),
    (lambda client: client.remove_label("o", "r", 3, "50% done"), "/repos/o/r/issues/3/labels/50%25%20done"),
])
def test_a_declared_slash_goes_as_the_path_takes_it(monkeypatch, call, expected):
    sent = []
    monkeypatch.setattr(requests.Session, "request", lambda self, method, url, **k: sent.append(url) or _Answer())
    call(GitHubClient(token="t"))
    assert sent == ["https://api.github.com" + expected]


@pytest.mark.parametrize("call", [
    lambda client: client.create_or_update_file("o", "r", "./docs/a.md", "text", "message"),
    lambda client: client.delete_file("o", "r", "./docs/a.md", "message", "sha"),
])
def test_a_leading_dot_slash_names_the_same_file_in_a_write(monkeypatch, call):
    sent = []
    client = GitHubClient(token="t")
    monkeypatch.setattr(client, "_request", lambda method, path, **k: sent.append(path) or {})
    call(client)
    assert sent[-1] == "/repos/o/r/contents/docs/a.md"
