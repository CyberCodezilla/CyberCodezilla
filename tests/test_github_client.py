"""Tests for GitHubClient pagination, retries, rate limits, and error handling."""
from __future__ import annotations

import io
import json
import sys
from pathlib import Path
from urllib.error import HTTPError, URLError

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from github_client import GitHubAPIError, GitHubClient, RateLimitError


class _FakeHeaders(dict):
    def items(self):
        return super().items()


class _FakeResponse:
    def __init__(self, body: str, headers: dict[str, str] | None = None) -> None:
        self._body = body.encode("utf-8")
        self.headers = _FakeHeaders(headers or {})

    def read(self) -> bytes:
        return self._body

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False


def test_rest_pagination_follows_link_next():
    calls: list[str] = []

    def fake_opener(req, timeout=30):
        calls.append(req.full_url)
        if req.full_url.endswith("page=1") or "page=2" not in req.full_url:
            return _FakeResponse(
                json.dumps([{"name": "repo-1"}, {"name": "repo-2"}]),
                headers={"link": '<https://api.github.com/users/CyberCodezilla/repos?type=owner&per_page=2&page=2>; rel="next"'},
            )
        return _FakeResponse(json.dumps([{"name": "repo-3"}]), headers={})

    client = GitHubClient(token="dummy-token", opener=fake_opener, sleeper=lambda _: None)
    items = client.get_paginated_rest("/users/CyberCodezilla/repos?type=owner&per_page=2&page=1")
    assert [x["name"] for x in items] == ["repo-1", "repo-2", "repo-3"]
    assert len(calls) == 2


def test_rate_limit_retries_then_raises():
    sleeps: list[float] = []

    def fake_opener(req, timeout=30):
        hdrs = _FakeHeaders({"X-RateLimit-Remaining": "0", "Retry-After": "1"})
        raise HTTPError(req.full_url, 429, "Too Many Requests", hdrs, io.BytesIO(b"{}"))

    client = GitHubClient(token="dummy", max_retries=3, opener=fake_opener, sleeper=sleeps.append)
    with pytest.raises(RateLimitError):
        client.request_json("https://api.github.com/users/CyberCodezilla")
    assert sleeps == [1.0, 1.0]


def test_transient_503_recovers_on_retry():
    attempts = 0
    sleeps: list[float] = []

    def fake_opener(req, timeout=30):
        nonlocal attempts
        attempts += 1
        if attempts < 2:
            raise HTTPError(req.full_url, 503, "Service Unavailable", _FakeHeaders(), io.BytesIO(b""))
        return _FakeResponse(json.dumps({"login": "CyberCodezilla"}))

    client = GitHubClient(token="dummy", max_retries=3, opener=fake_opener, sleeper=sleeps.append)
    data, _ = client.request_json("https://api.github.com/users/CyberCodezilla")
    assert data["login"] == "CyberCodezilla"
    assert attempts == 2
    assert sleeps == [1.0]


def test_network_error_and_malformed_json_raise_api_error():
    def net_fail(req, timeout=30):
        raise URLError("DNS lookup failed")

    client = GitHubClient(token="dummy", max_retries=2, opener=net_fail, sleeper=lambda _: None)
    with pytest.raises(GitHubAPIError):
        client.request_json("https://api.github.com/users/CyberCodezilla")

    def bad_json(req, timeout=30):
        return _FakeResponse("{not valid json")

    client2 = GitHubClient(token="dummy", opener=bad_json, sleeper=lambda _: None)
    with pytest.raises(GitHubAPIError):
        client2.request_json("https://api.github.com/users/CyberCodezilla")


def test_graphql_error_raises_api_error():
    def gql_err(req, timeout=30):
        return _FakeResponse(json.dumps({"errors": [{"message": "Bad credentials"}]}))

    client = GitHubClient(token="dummy", opener=gql_err, sleeper=lambda _: None)
    with pytest.raises(GitHubAPIError, match="GraphQL errors"):
        client.graphql("query { viewer { login } }")
