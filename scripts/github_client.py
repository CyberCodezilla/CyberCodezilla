"""Resilient GitHub REST & GraphQL client with pagination, rate-limit handling, and retries."""
from __future__ import annotations

import json
import os
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Any, Callable
from urllib.error import HTTPError, URLError
from urllib.parse import quote
from urllib.request import Request, urlopen


class GitHubAPIError(RuntimeError):
    """Raised when GitHub API returns a non-recoverable or invalid response."""

    def __init__(self, message: str, status_code: int | None = None) -> None:
        super().__init__(message)
        self.status_code = status_code


class RateLimitError(GitHubAPIError):
    """Raised when GitHub API rate limits are exhausted."""


_NEXT_LINK_RE = re.compile(r'<([^>]+)>;\s*rel="next"')


class GitHubClient:
    """Thread-safe, dependency-free GitHub API client."""

    REST_BASE = "https://api.github.com"
    GRAPHQL_URL = "https://api.github.com/graphql"

    def __init__(
        self,
        token: str | None = None,
        user_agent: str = "CyberCodezilla-autonomous-profile",
        timeout: int = 30,
        max_retries: int = 3,
        opener: Callable[..., Any] | None = None,
        sleeper: Callable[[float], None] | None = None,
    ) -> None:
        self.token = token if token is not None else os.environ.get("GITHUB_TOKEN", "")
        self.user_agent = user_agent
        self.timeout = timeout
        self.max_retries = max_retries
        self._opener = opener or urlopen
        self._sleep = sleeper or time.sleep

    def _headers(self, extra: dict[str, str] | None = None) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": self.user_agent,
        }
        if self.token:
            headers["Authorization"] = f"Bearer {self.token}"
        if extra:
            headers.update(extra)
        return headers

    def request_json(
        self,
        url: str,
        payload: dict[str, Any] | None = None,
    ) -> tuple[Any, dict[str, str]]:
        """Execute a JSON HTTP request with exponential backoff and rate-limit awareness."""
        body_bytes = json.dumps(payload).encode("utf-8") if payload is not None else None
        extra_headers = {"Content-Type": "application/json"} if payload is not None else None

        for attempt in range(self.max_retries):
            req = Request(url, data=body_bytes, headers=self._headers(extra_headers))
            try:
                with self._opener(req, timeout=self.timeout) as resp:
                    raw = resp.read().decode("utf-8")
                    resp_headers = {k.lower(): v for k, v in resp.headers.items()} if resp.headers else {}
                try:
                    data = json.loads(raw)
                except json.JSONDecodeError as exc:
                    raise GitHubAPIError(f"Malformed JSON from GitHub API ({url}): {exc}") from exc
                return data, resp_headers

            except HTTPError as exc:
                err_headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
                remaining = err_headers.get("x-ratelimit-remaining")
                retry_after = err_headers.get("retry-after")

                if exc.code == 401:
                    raise GitHubAPIError("GitHub API authentication failed (HTTP 401).", status_code=401)

                if exc.code in (403, 429) and (remaining == "0" or retry_after or exc.code == 429):
                    wait_seconds = self._compute_backoff(attempt, err_headers)
                    if attempt == self.max_retries - 1 or wait_seconds > 60:
                        raise RateLimitError(
                            f"GitHub API rate limit reached (HTTP {exc.code}).",
                            status_code=exc.code,
                        ) from exc
                    self._sleep(wait_seconds)
                    continue

                if exc.code in (500, 502, 503, 504) and attempt < self.max_retries - 1:
                    self._sleep(self._compute_backoff(attempt, err_headers))
                    continue

                raise GitHubAPIError(
                    f"GitHub API request failed ({url}): HTTP {exc.code}",
                    status_code=exc.code,
                ) from exc

            except (URLError, TimeoutError, OSError) as exc:
                if attempt == self.max_retries - 1:
                    raise GitHubAPIError(f"Network error contacting GitHub API ({url}): {exc}") from exc
                self._sleep(2**attempt)

        raise GitHubAPIError(f"Exhausted retries for {url}")

    @staticmethod
    def _compute_backoff(attempt: int, headers: dict[str, str]) -> float:
        retry_after = headers.get("retry-after")
        if retry_after and retry_after.isdigit():
            return float(retry_after)
        reset_ts = headers.get("x-ratelimit-reset")
        if headers.get("x-ratelimit-remaining") == "0" and reset_ts and reset_ts.isdigit():
            delta = max(1.0, float(reset_ts) - time.time() + 1.0)
            return delta
        return float(2**attempt)

    def graphql(self, query: str, variables: dict[str, Any] | None = None) -> dict[str, Any]:
        """Execute a GraphQL query against GitHub GraphQL v4."""
        if not self.token:
            raise GitHubAPIError("GITHUB_TOKEN is required for GraphQL queries.")
        data, _ = self.request_json(
            self.GRAPHQL_URL,
            payload={"query": query, "variables": variables or {}},
        )
        if not isinstance(data, dict):
            raise GitHubAPIError("Unexpected non-object GraphQL response.")
        if data.get("errors"):
            raise GitHubAPIError(f"GitHub GraphQL errors: {data['errors']}")
        if "data" not in data or not isinstance(data["data"], dict):
            raise GitHubAPIError("Missing 'data' key in GraphQL response.")
        return data["data"]

    def get_paginated_rest(self, path: str) -> list[dict[str, Any]]:
        """Fetch all pages from a REST collection endpoint."""
        items: list[dict[str, Any]] = []
        next_url: str | None = f"{self.REST_BASE}{path}"
        seen_urls: set[str] = set()

        while next_url:
            if next_url in seen_urls:
                break
            seen_urls.add(next_url)
            data, headers = self.request_json(next_url)
            if not isinstance(data, list):
                raise GitHubAPIError(f"Expected list response from {next_url}, got {type(data).__name__}")
            items.extend(data)
            link_header = headers.get("link", "")
            match = _NEXT_LINK_RE.search(link_header)
            next_url = match.group(1) if match else None

        return items

    def fetch_user_profile_and_contributions(
        self,
        username: str,
        now: datetime | None = None,
    ) -> dict[str, Any]:
        """Fetch public profile metadata, followers, PR/issue counts, and 365-day calendar."""
        now_dt = now or datetime.now(timezone.utc)
        from_dt = (now_dt - timedelta(days=364)).replace(hour=0, minute=0, second=0, microsecond=0)

        query = """
        query($login: String!, $from: DateTime!, $to: DateTime!) {
          user(login: $login) {
            login
            name
            bio
            location
            websiteUrl
            followers { totalCount }
            following { totalCount }
            repositories(privacy: PUBLIC, ownerAffiliations: OWNER) {
              totalCount
            }
            publicPullRequests: pullRequests {
              totalCount
            }
            publicIssues: issues {
              totalCount
            }
            contributionsCollection(from: $from, to: $to) {
              totalCommitContributions
              totalPullRequestContributions
              totalIssueContributions
              totalPullRequestReviewContributions
              restrictedContributionsCount
              contributionCalendar {
                totalContributions
                weeks {
                  contributionDays {
                    date
                    contributionCount
                  }
                }
              }
            }
          }
        }
        """
        gql = self.graphql(
            query,
            variables={
                "login": username,
                "from": from_dt.isoformat(),
                "to": now_dt.isoformat(),
            },
        )
        user = gql.get("user")
        if not user:
            raise GitHubAPIError(f"GitHub user {username!r} not found.")

        cc = user.get("contributionsCollection") or {}
        cal = cc.get("contributionCalendar") or {}
        days = sorted(
            (day["date"], int(day["contributionCount"]))
            for week in cal.get("weeks", [])
            for day in week.get("contributionDays", [])
        )
        if len(days) < 350 or len({d for d, _ in days}) != len(days):
            raise GitHubAPIError("Contribution calendar data incomplete or invalid.")

        total_reported = int(cal.get("totalContributions", -1))
        if sum(n for _, n in days) != total_reported:
            raise GitHubAPIError(
                f"Contribution calendar total mismatch: sum={sum(n for _, n in days)} vs total={total_reported}"
            )

        # Also query REST user endpoint to cross-check public_repos & followers
        rest_user, _ = self.request_json(f"{self.REST_BASE}/users/{quote(username, safe='')}")
        if not isinstance(rest_user, dict):
            raise GitHubAPIError("Invalid user profile response from REST endpoint.")

        return {
            "login": user.get("login", username),
            "name": user.get("name") or rest_user.get("name"),
            "bio": user.get("bio") or rest_user.get("bio"),
            "website_url": user.get("websiteUrl") or rest_user.get("blog"),
            "public_repos": int(rest_user["public_repos"]),
            "followers": int(rest_user["followers"]),
            "following": int(rest_user["following"]),
            "calendar_days": days,
            "contributions_12m_total": total_reported,
            "restricted_contributions_12m": cc.get("restrictedContributionsCount"),
            "commit_contributions_12m": cc.get("totalCommitContributions"),
            "pr_contributions_12m": cc.get("totalPullRequestContributions"),
            "issue_contributions_12m": cc.get("totalIssueContributions"),
            "review_contributions_12m": cc.get("totalPullRequestReviewContributions"),
            "authored_prs_total": (user.get("publicPullRequests") or {}).get("totalCount"),
            "authored_issues_total": (user.get("publicIssues") or {}).get("totalCount"),
        }

    def fetch_owned_repositories(self, username: str) -> list[dict[str, Any]]:
        """Discover all owned repositories via REST pagination + enrich via GraphQL."""
        rest_repos = self.get_paginated_rest(
            f"/users/{quote(username, safe='')}/repos?type=owner&per_page=100"
        )
        # Enrich public repos with GraphQL metadata (languages, topics, commits, releases, PRs, issues)
        gql_meta: dict[str, dict[str, Any]] = {}
        if self.token:
            cursor: str | None = None
            while True:
                query = """
                query($login: String!, $cursor: String) {
                  user(login: $login) {
                    repositories(
                      first: 40
                      after: $cursor
                      ownerAffiliations: OWNER
                      privacy: PUBLIC
                      orderBy: {field: PUSHED_AT, direction: DESC}
                    ) {
                      pageInfo { hasNextPage endCursor }
                      nodes {
                        name
                        description
                        url
                        homepageUrl
                        isPrivate
                        isFork
                        isArchived
                        isTemplate
                        diskUsage
                        createdAt
                        updatedAt
                        pushedAt
                        stargazerCount
                        forkCount
                        watchers { totalCount }
                        licenseInfo { spdxId name }
                        primaryLanguage { name color }
                        repositoryTopics(first: 20) {
                          nodes { topic { name } }
                        }
                        languages(first: 20, orderBy: {field: SIZE, direction: DESC}) {
                          totalSize
                          edges {
                            size
                            node { name color }
                          }
                        }
                        releases(first: 5, orderBy: {field: CREATED_AT, direction: DESC}) {
                          totalCount
                          nodes { tagName publishedAt isPrerelease }
                        }
                        issues(states: [OPEN, CLOSED]) { totalCount }
                        pullRequests(states: [OPEN, MERGED, CLOSED]) { totalCount }
                        defaultBranchRef {
                          name
                          target {
                            ... on Commit {
                              oid
                              history(first: 40) {
                                totalCount
                                nodes {
                                  committedDate
                                  messageHeadline
                                }
                              }
                            }
                          }
                        }
                      }
                    }
                  }
                }
                """
                data = self.graphql(query, variables={"login": username, "cursor": cursor})
                repo_conn = (data.get("user") or {}).get("repositories") or {}
                for node in repo_conn.get("nodes") or []:
                    if node and node.get("name"):
                        gql_meta[node["name"]] = node
                page_info = repo_conn.get("pageInfo") or {}
                if not page_info.get("hasNextPage"):
                    break
                cursor = page_info.get("endCursor")

        merged: list[dict[str, Any]] = []
        for repo in rest_repos:
            name = repo.get("name", "")
            gnode = gql_meta.get(name, {})
            default_branch = repo.get("default_branch") or (
                (gnode.get("defaultBranchRef") or {}).get("name")
            )
            branch_target = (gnode.get("defaultBranchRef") or {}).get("target") or {}
            history = branch_target.get("history") or {}

            langs: dict[str, int] = {}
            for edge in ((gnode.get("languages") or {}).get("edges") or []):
                lang_name = (edge.get("node") or {}).get("name")
                if lang_name:
                    langs[lang_name] = int(edge.get("size", 0))

            topics = [
                n["topic"]["name"]
                for n in ((gnode.get("repositoryTopics") or {}).get("nodes") or [])
                if n and n.get("topic")
            ] or list(repo.get("topics") or [])

            lic = gnode.get("licenseInfo") or repo.get("license") or {}
            merged.append(
                {
                    "name": name,
                    "full_name": repo.get("full_name", f"{username}/{name}"),
                    "html_url": gnode.get("url") or repo.get("html_url"),
                    "homepage": gnode.get("homepageUrl") or repo.get("homepage"),
                    "description": gnode.get("description") if gnode.get("description") is not None else repo.get("description"),
                    "private": bool(repo.get("private", gnode.get("isPrivate", False))),
                    "fork": bool(repo.get("fork", gnode.get("isFork", False))),
                    "archived": bool(repo.get("archived", gnode.get("isArchived", False))),
                    "is_template": bool(repo.get("is_template", gnode.get("isTemplate", False))),
                    "size_kb": int(repo.get("size", gnode.get("diskUsage", 0) or 0)),
                    "stars": int(gnode.get("stargazerCount", repo.get("stargazers_count", 0)) or 0),
                    "forks": int(gnode.get("forkCount", repo.get("forks_count", 0)) or 0),
                    "watchers": int(((gnode.get("watchers") or {}).get("totalCount")) or repo.get("watchers_count", 0) or 0),
                    "open_issues_count": int(repo.get("open_issues_count", 0) or 0),
                    "issues_total": int((gnode.get("issues") or {}).get("totalCount", 0) or 0),
                    "pull_requests_total": int((gnode.get("pullRequests") or {}).get("totalCount", 0) or 0),
                    "releases_count": int((gnode.get("releases") or {}).get("totalCount", 0) or 0),
                    "created_at": gnode.get("createdAt") or repo.get("created_at"),
                    "updated_at": gnode.get("updatedAt") or repo.get("updated_at"),
                    "pushed_at": gnode.get("pushedAt") or repo.get("pushed_at"),
                    "default_branch": default_branch or "main",
                    "head_sha": branch_target.get("oid"),
                    "primary_language": ((gnode.get("primaryLanguage") or {}).get("name")) or repo.get("language"),
                    "languages": langs,
                    "topics": topics,
                    "license": lic.get("spdxId") or lic.get("spdx_id") or lic.get("name"),
                    "commit_total": int(history.get("totalCount", 0) or 0),
                    "recent_commits": [
                        {
                            "date": c.get("committedDate", ""),
                            "message": c.get("messageHeadline", ""),
                        }
                        for c in (history.get("nodes") or [])
                        if c
                    ],
                }
            )
        return merged

    def fetch_repo_languages(self, owner: str, repo_name: str) -> dict[str, int]:
        """Fallback REST call to fetch language byte distribution for one repository."""
        url = f"{self.REST_BASE}/repos/{quote(owner, safe='')}/{quote(repo_name, safe='')}/languages"
        data, _ = self.request_json(url)
        if not isinstance(data, dict):
            raise GitHubAPIError(f"Unexpected languages response for {owner}/{repo_name}")
        return {str(k): int(v) for k, v in data.items()}

    def fetch_repo_tree(self, owner: str, repo_name: str, ref: str = "HEAD") -> tuple[list[dict[str, Any]], bool]:
        """Fetch recursive git tree blobs for a repository."""
        url = (
            f"{self.REST_BASE}/repos/{quote(owner, safe='')}/"
            f"{quote(repo_name, safe='')}/git/trees/{quote(ref, safe='')}?recursive=1"
        )
        try:
            data, _ = self.request_json(url)
        except GitHubAPIError as exc:
            # GitHub returns 409 Conflict for truly empty repositories (no commits/HEAD)
            if exc.status_code in (404, 409):
                return [], False
            raise
        if not isinstance(data, dict):
            raise GitHubAPIError(f"Unexpected tree response for {owner}/{repo_name}")
        blobs = [
            {"path": item["path"], "size": int(item.get("size", 0) or 0)}
            for item in data.get("tree", [])
            if item.get("type") == "blob" and item.get("path")
        ]
        return blobs, bool(data.get("truncated", False))

    def fetch_repo_files(
        self,
        owner: str,
        repo_name: str,
        paths: list[str],
        ref: str = "HEAD",
        chunk_size: int = 20,
    ) -> dict[str, str]:
        """Fetch text file contents in batched GraphQL queries."""
        if not paths:
            return {}
        results: dict[str, str] = {}
        unique_paths = list(dict.fromkeys(paths))

        if self.token:
            for start in range(0, len(unique_paths), chunk_size):
                chunk = unique_paths[start : start + chunk_size]
                aliases = []
                var_defs = ["$owner: String!", "$name: String!"]
                variables: dict[str, Any] = {"owner": owner, "name": repo_name}
                for idx, path in enumerate(chunk):
                    vname = f"expr{idx}"
                    var_defs.append(f"${vname}: String!")
                    variables[vname] = f"{ref}:{path}"
                    aliases.append(
                        f"f{idx}: object(expression: ${vname}) {{ ... on Blob {{ byteSize isBinary text }} }}"
                    )
                query = (
                    f"query({', '.join(var_defs)}) {{\n"
                    f"  repository(owner: $owner, name: $name) {{\n"
                    f"    {' '.join(aliases)}\n"
                    f"  }}\n"
                    f"}}"
                )
                data = self.graphql(query, variables=variables)
                repo_obj = data.get("repository") or {}
                for idx, path in enumerate(chunk):
                    blob = repo_obj.get(f"f{idx}")
                    if blob and not blob.get("isBinary") and blob.get("text") is not None:
                        results[path] = blob["text"]
            return results

        # Unauthenticated fallback via raw.githubusercontent.com
        for path in unique_paths:
            raw_url = (
                f"https://raw.githubusercontent.com/{quote(owner, safe='')}/"
                f"{quote(repo_name, safe='')}/{quote(ref, safe='')}/{quote(path, safe='/')}"
            )
            req = Request(raw_url, headers={"User-Agent": self.user_agent})
            try:
                with self._opener(req, timeout=self.timeout) as resp:
                    results[path] = resp.read().decode("utf-8", errors="replace")
            except (HTTPError, URLError, TimeoutError, OSError):
                continue
        return results
