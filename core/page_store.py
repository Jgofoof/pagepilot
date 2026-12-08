"""Kho lưu thông tin các Page (data/pages.json, quyền 600)."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from datetime import date, datetime
from pathlib import Path

from config.settings import DATA_DIR


@dataclass
class Page:
    page_id: str
    name: str = ""
    token: str = ""
    tag: str = "default"
    status: str = "unchecked"   # unchecked | live | token_error
    fans: int = 0
    last_checked: str = ""
    last_post: str = ""
    posts_today: int = 0
    posts_date: str = ""


class PageStore:
    def __init__(self, path: Path | None = None) -> None:
        self.path = path or (DATA_DIR / "pages.json")
        self._pages: list[Page] = []
        self.load()

    # ---------- I/O ----------
    def load(self) -> None:
        try:
            raw = json.loads(self.path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            self._pages = []
            return
        names = {f.name for f in fields(Page)}
        self._pages = [Page(**{k: v for k, v in r.items() if k in names}) for r in raw if "page_id" in r]

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        tmp = self.path.with_suffix(".tmp")
        tmp.write_text(json.dumps([asdict(p) for p in self._pages], ensure_ascii=False, indent=2), encoding="utf-8")
        try:
            os.chmod(tmp, 0o600)
        except OSError:
            pass
        tmp.replace(self.path)

    # ---------- truy vấn ----------
    def all(self) -> list[Page]:
        return list(self._pages)

    def get(self, page_id: str) -> Page | None:
        return next((p for p in self._pages if p.page_id == page_id), None)

    def today_count(self, page: Page) -> int:
        return page.posts_today if page.posts_date == date.today().isoformat() else 0

    def stats(self) -> dict[str, int]:
        pages = self._pages
        return {
            "Tổng": len(pages),
            "Live": sum(p.status == "live" for p in pages),
            "Token lỗi": sum(p.status == "token_error" for p in pages),
            "Chưa kiểm tra": sum(p.status == "unchecked" for p in pages),
            "Đã đăng hôm nay": sum(self.today_count(p) > 0 for p in pages),
        }

    def select(self, raw: str) -> list[Page]:
        """'all' | tên tag | '1,3,5' | '2-4'."""
        pages = self._pages
        raw = raw.strip().lower()
        if raw in ("", "all", "*"):
            return list(pages)
        tagged = [p for p in pages if p.tag.lower() == raw]
        if tagged:
            return tagged
        idx: set[int] = set()
        for part in raw.split(","):
            part = part.strip()
            if "-" in part:
                a, _, b = part.partition("-")
                if a.isdigit() and b.isdigit():
                    idx.update(range(int(a), int(b) + 1))
            elif part.isdigit():
                idx.add(int(part))
        return [pages[i - 1] for i in sorted(idx) if 1 <= i <= len(pages)]

    # ---------- thay đổi ----------
    def upsert(self, page: Page, save: bool = True) -> None:
        cur = self.get(page.page_id)
        if cur:
            cur.token = page.token or cur.token
            cur.name = page.name or cur.name
            cur.tag = page.tag or cur.tag
        else:
            self._pages.append(page)
        if save:
            self.save()

    def update(self, page_id: str, **changes: object) -> None:
        page = self.get(page_id)
        if page:
            for k, v in changes.items():
                setattr(page, k, v)
            self.save()

    def remove(self, page_id: str) -> None:
        self._pages = [p for p in self._pages if p.page_id != page_id]
        self.save()

    def mark_posted(self, page_id: str) -> None:
        page = self.get(page_id)
        if not page:
            return
        today = date.today().isoformat()
        page.posts_today = (page.posts_today + 1) if page.posts_date == today else 1
        page.posts_date = today
        page.last_post = datetime.now().strftime("%Y-%m-%d %H:%M")
        self.save()

    # ---------- nhập / xuất ----------
    def import_file(self, path: str, default_tag: str = "default") -> tuple[int, int]:
        """Nhận .json (list object) hoặc .txt với mỗi dòng `page_id|token|tag`."""
        text = Path(path).expanduser().read_text(encoding="utf-8")
        added = skipped = 0
        rows: list[Page] = []
        if path.lower().endswith(".json"):
            names = {f.name for f in fields(Page)}
            for r in json.loads(text):
                if r.get("page_id") and r.get("token"):
                    rows.append(Page(**{k: v for k, v in r.items() if k in names}))
        else:
            for line in text.splitlines():
                line = line.strip()
                if not line or line.startswith("#"):
                    continue
                parts = [x.strip() for x in line.split("|")]
                if len(parts) >= 2 and parts[0] and parts[1]:
                    rows.append(Page(page_id=parts[0], token=parts[1],
                                     tag=parts[2] if len(parts) > 2 and parts[2] else default_tag))
        for p in rows:
            if self.get(p.page_id):
                skipped += 1
            else:
                added += 1
            self.upsert(p, save=False)
        self.save()
        return added, skipped

    def export_json(self, path: str, include_token: bool = False) -> int:
        out = []
        for p in self._pages:
            d = asdict(p)
            if not include_token:
                d["token"] = ""
            out.append(d)
        Path(path).expanduser().write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
        return len(out)
