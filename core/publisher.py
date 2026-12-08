"""Đăng bài hàng loạt lên nhiều Page, có nghỉ ngẫu nhiên và giới hạn bài/ngày."""
from __future__ import annotations

import random
import time
from dataclasses import dataclass
from typing import Callable

from config.settings import Settings
from core.graph_client import GraphClient, GraphError
from core.page_store import Page, PageStore
from utils.logger import get_logger

log = get_logger()


@dataclass
class Result:
    page: Page
    ok: bool
    detail: str


def run_batch(pages: list[Page], client: GraphClient, store: PageStore, settings: Settings,
              message: str, link: str | None, photo: str | None, schedule_ts: float | None,
              on_step: Callable[[int, int, Result], None] | None = None) -> list[Result]:
    results: list[Result] = []
    total = len(pages)
    try:
        for i, page in enumerate(pages):
            try:
                if not schedule_ts and store.today_count(page) >= settings.daily_limit:
                    res = Result(page, False, f"Đạt giới hạn {settings.daily_limit} bài/ngày")
                else:
                    data = client.publish(page, message, link, photo, schedule_ts)
                    if not schedule_ts:
                        store.mark_posted(page.page_id)
                    res = Result(page, True, str(data.get("post_id") or data.get("id") or "OK"))
            except GraphError as exc:
                if exc.is_token_error:
                    store.update(page.page_id, status="token_error")
                res = Result(page, False, str(exc))
            except Exception as exc:  # noqa: BLE001 - không để 1 Page làm sập cả đợt
                res = Result(page, False, f"Lỗi: {exc.__class__.__name__}")
            results.append(res)
            log.info("post page=%s ok=%s detail=%s", page.page_id, res.ok, res.detail)
            if on_step:
                on_step(i + 1, total, res)
            if i < total - 1:
                time.sleep(0.3 if settings.dry_run else random.uniform(settings.min_delay, settings.max_delay))
    except KeyboardInterrupt:
        log.warning("Người dùng dừng giữa chừng, đã xử lý %d/%d Page", len(results), total)
    return results
