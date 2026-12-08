"""Thành phần giao diện rich."""
from __future__ import annotations

from typing import Any

from rich import box
from rich.align import Align
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from config.settings import Settings
from core.page_store import Page, PageStore

console = Console()

STATUS = {
    "live": "[green]● Live[/]",
    "token_error": "[red]✖ Token lỗi[/]",
    "unchecked": "[yellow]○ Chưa kiểm tra[/]",
}

MENU = [
    ("1", "Danh sách Page"),
    ("2", "Thêm Page thủ công"),
    ("3", "Lấy Page tự động từ User token"),
    ("4", "Nhập Page từ file (.txt / .json)"),
    ("5", "Kiểm tra token & trạng thái"),
    ("6", "Đăng bài (ngay hoặc hẹn giờ)"),
    ("7", "Bài viết gần đây của 1 Page"),
    ("8", "Xuất danh sách / Xóa Page"),
    ("9", "Cài đặt"),
    ("0", "Thoát"),
]


def banner(settings: Settings) -> None:
    mode = "[bold yellow]DRY-RUN (mô phỏng)[/]" if settings.dry_run else "[bold green]LIVE (gửi thật)[/]"
    body = (f"[bold cyan]PagePilot[/] · Quản lý & đăng bài nhiều Fanpage\n"
            f"Chế độ: {mode} · Graph API {settings.graph_version}")
    console.print(Panel(Align.center(body), box=box.DOUBLE, border_style="cyan"))


def stats(store: PageStore) -> None:
    data = store.stats()
    table = Table(box=box.ROUNDED, header_style="bold magenta")
    for key in data:
        table.add_column(key, justify="center")
    table.add_row(*[str(v) for v in data.values()])
    console.print(table)


def menu() -> str:
    table = Table(box=box.SIMPLE, show_header=False)
    table.add_column(style="bold cyan", justify="right")
    table.add_column()
    for key, label in MENU:
        table.add_row(f"[{key}]", label)
    console.print(table)
    return console.input("[bold]Chọn › [/]").strip()


def pages_table(pages: list[Page], store: PageStore) -> None:
    if not pages:
        warn("Chưa có Page nào.")
        return
    table = Table(box=box.ROUNDED, header_style="bold cyan")
    for col in ("#", "Tên", "Page ID", "Tag", "Trạng thái", "Fans", "Hôm nay", "Đăng cuối"):
        table.add_column(col)
    for i, p in enumerate(pages, 1):
        table.add_row(str(i), p.name or "-", p.page_id, p.tag, STATUS.get(p.status, p.status),
                      f"{p.fans:,}", str(store.today_count(p)), p.last_post or "-")
    console.print(table)


def posts_table(posts: list[dict[str, Any]]) -> None:
    if not posts:
        warn("Không có bài viết.")
        return
    table = Table(box=box.ROUNDED, header_style="bold cyan")
    for col in ("Thời gian", "Nội dung", "Reactions", "Comments", "Link"):
        table.add_column(col, overflow="fold")
    for p in posts:
        msg = (p.get("message") or "(không có chữ)").replace("\n", " ")
        table.add_row(
            p.get("created_time", "")[:16].replace("T", " "), msg[:60],
            str(p.get("reactions", {}).get("summary", {}).get("total_count", 0)),
            str(p.get("comments", {}).get("summary", {}).get("total_count", 0)),
            p.get("permalink_url", "-"),
        )
    console.print(table)


def ok(msg: str) -> None:
    console.print(f"[green]✔ {msg}[/]")


def warn(msg: str) -> None:
    console.print(f"[yellow]⚠ {msg}[/]")


def error(msg: str) -> None:
    console.print(f"[red]✖ {msg}[/]")
