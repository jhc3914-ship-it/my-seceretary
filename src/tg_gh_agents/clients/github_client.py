"""GitHub REST API v3 client built on standard library HTTP."""

from __future__ import annotations

import base64
from typing import Any, Callable

from tg_gh_agents.clients.http_utils import request_json


class GitHubClient:
    """Lightweight GitHub REST API wrapper."""

    def __init__(
        self,
        token: str = "",
        *,
        base_url: str = "https://api.github.com",
        requester: Callable[..., Any] = request_json,
    ) -> None:
        self._token = token
        self._base_url = base_url.rstrip("/")
        self._request = requester

    def _headers(self) -> dict[str, str]:
        headers = {
            "Accept": "application/vnd.github+json",
            "User-Agent": "tg-github-ai-agents/0.1",
            "X-GitHub-Api-Version": "2022-11-28",
        }
        if self._token:
            headers["Authorization"] = f"Bearer {self._token}"
        return headers

    def _url(self, path: str) -> str:
        return f"{self._base_url}/{path.lstrip('/')}"

    def get_repo(self, repo: str) -> dict[str, Any]:
        return self._request("GET", self._url(f"/repos/{repo}"), headers=self._headers())

    def get_readme(self, repo: str) -> str:
        """Fetch and decode the repository README text if present."""
        data = self._request("GET", self._url(f"/repos/{repo}/readme"), headers=self._headers())
        encoded = data.get("content", "")
        if not encoded:
            return ""
        return base64.b64decode(encoded).decode("utf-8", errors="replace")

    def list_pull_requests(self, repo: str, *, state: str = "open", per_page: int = 10) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            self._url(f"/repos/{repo}/pulls"),
            headers=self._headers(),
            params={"state": state, "per_page": per_page, "sort": "updated", "direction": "desc"},
        )

    def get_pull_request(self, repo: str, pr_number: int) -> dict[str, Any]:
        return self._request("GET", self._url(f"/repos/{repo}/pulls/{pr_number}"), headers=self._headers())

    def get_pull_request_files(self, repo: str, pr_number: int, *, per_page: int = 30) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            self._url(f"/repos/{repo}/pulls/{pr_number}/files"),
            headers=self._headers(),
            params={"per_page": per_page},
        )

    def create_issue_comment(self, repo: str, issue_number: int, body: str) -> dict[str, Any]:
        return self._request(
            "POST",
            self._url(f"/repos/{repo}/issues/{issue_number}/comments"),
            headers=self._headers(),
            payload={"body": body},
        )

    def list_issues(
        self,
        repo: str,
        *,
        state: str = "open",
        since: str | None = None,
        per_page: int = 20,
    ) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            self._url(f"/repos/{repo}/issues"),
            headers=self._headers(),
            params={"state": state, "since": since, "per_page": per_page},
        )

    def create_issue(
        self,
        repo: str,
        *,
        title: str,
        body: str,
        labels: list[str] | None = None,
    ) -> dict[str, Any]:
        payload: dict[str, Any] = {"title": title, "body": body}
        if labels:
            payload["labels"] = labels
        return self._request("POST", self._url(f"/repos/{repo}/issues"), headers=self._headers(), payload=payload)

    def add_labels(self, repo: str, issue_number: int, labels: list[str]) -> list[dict[str, Any]]:
        return self._request(
            "POST",
            self._url(f"/repos/{repo}/issues/{issue_number}/labels"),
            headers=self._headers(),
            payload={"labels": labels},
        )

    def list_commits(self, repo: str, *, since: str | None = None, per_page: int = 30) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            self._url(f"/repos/{repo}/commits"),
            headers=self._headers(),
            params={"since": since, "per_page": per_page},
        )

    def list_releases(self, repo: str, *, per_page: int = 5) -> list[dict[str, Any]]:
        return self._request(
            "GET",
            self._url(f"/repos/{repo}/releases"),
            headers=self._headers(),
            params={"per_page": per_page},
        )

    def list_workflow_runs(self, repo: str, *, per_page: int = 10) -> dict[str, Any]:
        return self._request(
            "GET",
            self._url(f"/repos/{repo}/actions/runs"),
            headers=self._headers(),
            params={"per_page": per_page},
        )
