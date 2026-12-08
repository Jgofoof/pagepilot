"""Client mỏng cho Facebook Graph API (Fanpage). Có retry, backoff và dry-run."""
from __future__ import annotations

import time
from typing import Any

import requests

from config.settings import Settings
from core.page_store import Page

RATE_LIMIT_CODES = {4, 17, 32, 613, 80001, 80002, 80006}
TOKEN_CODES = {102, 190, 463, 467}


class GraphError(Exception):
    def __init__(self, message: str, code: int | None = None, status: int | None = None) -> None:
        super().__init__(message)
        self.code = code
        self.status = status

    @property
    def is_token_error(self) -> bool:
        return self.code in TOKEN_CODES

    @property
    def is_rate_limit(self) -> bool:
        return self.code in RATE_LIMIT_CODES


class GraphClient:
    def __init__(self, settings: Settings) -> None:
        self.settings = settings
        self.session = requests.Session()
        self.refresh()

    def refresh(self) -> None:
        """Gọi lại sau khi đổi proxy trong Cài đặt."""
        p = self.settings.proxy.strip()
        self.session.proxies = {"http": p, "https": p} if p else {}

    # ---------- lõi ----------
    def _request(self, method: str, path: str, token: str, params: dict | None = None,
                 data: dict | None = None, file_path: str | None = None) -> dict[str, Any]:
        if self.settings.dry_run:
            return self._simulate(method, path)
        url = f"https://graph.facebook.com/{self.settings.graph_version}/{path.strip('/')}"
        headers = {"Authorization": f"OAuth {token}"}   # token không nằm trên URL
        max_try = max(1, self.settings.max_retries)
        for attempt in range(1, max_try + 1):
            fh = open(file_path, "rb") if file_path else None
            try:
                resp = self.session.request(
                    method, url, params=params, data=data, headers=headers,
                    files={"source": fh} if fh else None, timeout=self.settings.timeout,
                )
            except requests.RequestException as exc:
                if attempt == max_try:
                    raise GraphError(f"Lỗi mạng: {exc.__class__.__name__}") from exc
                time.sleep(2 ** attempt)
                continue
            finally:
                if fh:
                    fh.close()
            try:
                body = resp.json()
            except ValueError:
                body = {}
            if resp.ok and "error" not in body:
                return body
            err = body.get("error", {})
            gerr = GraphError(err.get("message", f"HTTP {resp.status_code}"), err.get("code"), resp.status_code)
            if gerr.is_rate_limit and attempt < max_try:
                time.sleep(30 * attempt)
                continue
            raise gerr
        raise GraphError("Không thể hoàn tất yêu cầu")

    @staticmethod
    def _simulate(method: str, path: str) -> dict[str, Any]:
        time.sleep(0.2)
        path = path.strip("/")
        if method == "GET" and path == "me/accounts":
            return {"data": [
                {"id": "1000001", "name": "Shop Demo A", "access_token": "DRYRUN_A"},
                {"id": "1000002", "name": "Shop Demo B", "access_token": "DRYRUN_B"},
            ]}
        if method == "GET" and path.endswith("/posts"):
            return {"data": [{
                "id": "1_1", "message": "Bài mô phỏng", "created_time": "2026-12-08T09:00:00+0000",
                "permalink_url": "https://facebook.com/dryrun",
                "reactions": {"summary": {"total_count": 12}}, "comments": {"summary": {"total_count": 3}},
            }]}
        if method == "GET":
            return {"id": path, "name": f"Page {path}", "fan_count": 1234, "followers_count": 1300}
        return {"id": f"{path}_dry", "post_id": f"{path}_dry"}

    # ---------- API công khai ----------
    def list_managed_pages(self, user_token: str) -> list[dict[str, Any]]:
        """Lấy mọi Page (kèm Page token) mà User token quản lý."""
        out: list[dict[str, Any]] = []
        after = None
        while True:
            params: dict[str, Any] = {"fields": "id,name,access_token", "limit": 100}
            if after:
                params["after"] = after
            body = self._request("GET", "me/accounts", user_token, params=params)
            out.extend(body.get("data", []))
            paging = body.get("paging", {})
            after = paging.get("cursors", {}).get("after")
            if not paging.get("next") or not after:
                return out

    def check_page(self, page: Page) -> dict[str, Any]:
        return self._request("GET", page.page_id, page.token,
                             params={"fields": "name,fan_count,followers_count"})

    def recent_posts(self, page: Page, limit: int = 10) -> list[dict[str, Any]]:
        fields = ("message,created_time,permalink_url,"
                  "reactions.summary(true).limit(0),comments.summary(true).limit(0)")
        body = self._request("GET", f"{page.page_id}/posts", page.token,
                             params={"fields": fields, "limit": limit})
        return body.get("data", [])

    def publish(self, page: Page, message: str = "", link: str | None = None,
                photo: str | None = None, schedule_ts: float | None = None) -> dict[str, Any]:
        data: dict[str, Any] = {}
        if schedule_ts:
            data["published"] = "false"
            data["scheduled_publish_time"] = str(int(schedule_ts))
        if photo:
            data["caption"] = message
            if photo.startswith(("http://", "https://")):
                data["url"] = photo
                return self._request("POST", f"{page.page_id}/photos", page.token, data=data)
            return self._request("POST", f"{page.page_id}/photos", page.token, data=data, file_path=photo)
        if message:
            data["message"] = message
        if link:
            data["link"] = link
        return self._request("POST", f"{page.page_id}/feed", page.token, data=data)
