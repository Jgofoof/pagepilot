#!/usr/bin/env python3
"""PagePilot - quản lý & đăng bài nhiều Fanpage qua Graph API chính thức."""
from __future__ import annotations

import time
from datetime import datetime, timedelta
from pathlib import Path

from rich.progress import BarColumn, Progress, SpinnerColumn, TextColumn, TimeElapsedColumn
from rich.prompt import Confirm, Prompt

from config.settings import Settings, ensure_dirs
from core.graph_client import GraphClient, GraphError
from core.page_store import Page, PageStore
from core.publisher import Result, run_batch
from ui import dashboard as ui
from utils.logger import get_logger

console = ui.console
log = get_logger()


def select_pages(store: PageStore) -> list[Page]:
    pages = store.all()
    if not pages:
        ui.warn("Chưa có Page nào. Hãy thêm Page trước.")
        return []
    ui.pages_table(pages, store)
    raw = Prompt.ask("Chọn Page ('1,3' | '1-4' | 'all' | tên tag)", default="all")
    chosen = store.select(raw)
    if not chosen:
        ui.warn("Không khớp Page nào.")
    return chosen


def cmd_add(store: PageStore) -> None:
    pid = Prompt.ask("Page ID").strip()
    token = Prompt.ask("Page Access Token (ẩn khi gõ)", password=True).strip()
    if not pid or not token:
        ui.error("Thiếu Page ID hoặc token.")
        return
    name = Prompt.ask("Tên gợi nhớ", default=pid).strip()
    tag = Prompt.ask("Tag / nhóm", default="default").strip()
    store.upsert(Page(page_id=pid, name=name, token=token, tag=tag))
    ui.ok(f"Đã lưu Page {name}")


def cmd_user_token(store: PageStore, client: GraphClient) -> None:
    token = Prompt.ask("User Access Token (ẩn khi gõ)", password=True).strip()
    if not token:
        return
    tag = Prompt.ask("Gán tag cho các Page lấy về", default="default").strip()
    try:
        with console.status("Đang lấy danh sách Page..."):
            items = client.list_managed_pages(token)
    except GraphError as exc:
        ui.error(f"Không lấy được: {exc}")
        return
    for it in items:
        if it.get("id") and it.get("access_token"):
            store.upsert(Page(page_id=it["id"], name=it.get("name", it["id"]),
                              token=it["access_token"], tag=tag), save=False)
    store.save()
    ui.ok(f"Đã nhập {len(items)} Page")


def cmd_import(store: PageStore) -> None:
    path = Prompt.ask("Đường dẫn file (.txt dòng `page_id|token|tag` hoặc .json)").strip()
    try:
        added, skipped = store.import_file(path)
        ui.ok(f"Thêm mới {added}, cập nhật {skipped}")
    except (OSError, ValueError) as exc:
        ui.error(f"Không đọc được file: {exc}")


def cmd_check(store: PageStore, client: GraphClient) -> None:
    pages = select_pages(store)
    if not pages:
        return
    now = datetime.now().strftime("%Y-%m-%d %H:%M")
    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TimeElapsedColumn(), console=console) as prog:
        task = prog.add_task("Đang kiểm tra", total=len(pages))
        for p in pages:
            try:
                info = client.check_page(p)
                store.update(p.page_id, status="live", last_checked=now,
                             name=info.get("name") or p.name,
                             fans=int(info.get("fan_count") or info.get("followers_count") or 0))
            except GraphError as exc:
                store.update(p.page_id, last_checked=now,
                             status="token_error" if exc.is_token_error else "unchecked")
                log.warning("check %s: %s", p.page_id, exc)
            prog.advance(task)
            time.sleep(0.4)
    ui.pages_table(store.all(), store)


def load_message(raw: str) -> str:
    raw = raw.strip()
    if raw.startswith("@"):
        return Path(raw[1:]).expanduser().read_text(encoding="utf-8").strip()
    return raw.replace("\\n", "\n")


def ask_schedule() -> float | None:
    raw = Prompt.ask("Thời điểm đăng (YYYY-MM-DD HH:MM, giờ trên máy)").strip()
    try:
        dt = datetime.strptime(raw, "%Y-%m-%d %H:%M")
    except ValueError:
        ui.error("Sai định dạng.")
        return None
    now = datetime.now()
    if dt < now + timedelta(minutes=11) or dt > now + timedelta(days=29):
        ui.error("Facebook chỉ cho hẹn giờ từ 10 phút đến 30 ngày tới.")
        return None
    return dt.timestamp()


def cmd_post(store: PageStore, client: GraphClient, settings: Settings) -> None:
    pages = select_pages(store)
    if not pages:
        return
    try:
        message = load_message(Prompt.ask("Nội dung (\\n = xuống dòng, @file.txt = đọc từ file)", default=""))
    except OSError as exc:
        ui.error(f"Không đọc được file nội dung: {exc}")
        return
    link = Prompt.ask("Link đính kèm (Enter bỏ qua)", default="").strip() or None
    photo = Prompt.ask("Ảnh: URL hoặc đường dẫn file (Enter bỏ qua)", default="").strip() or None
    if photo and not photo.startswith(("http://", "https://")):
        photo = str(Path(photo).expanduser())
        if not Path(photo).is_file():
            ui.error("Không tìm thấy file ảnh.")
            return
    if not (message or link or photo):
        ui.error("Bài đăng trống.")
        return
    schedule_ts = None
    if Confirm.ask("Hẹn giờ đăng?", default=False):
        schedule_ts = ask_schedule()
        if schedule_ts is None:
            return
    if len(pages) > 1 and not Confirm.ask(
        "Cùng một nội dung trên nhiều Page dễ bị giảm phân phối. Nên biến tấu từng Page. Vẫn tiếp tục?",
        default=True,
    ):
        return
    if not Confirm.ask(f"Xác nhận đăng lên {len(pages)} Page?", default=True):
        return

    with Progress(SpinnerColumn(), TextColumn("{task.description}"), BarColumn(),
                  TextColumn("{task.completed}/{task.total}"), TimeElapsedColumn(), console=console) as prog:
        task = prog.add_task("Đang đăng", total=len(pages))

        def on_step(done: int, total: int, res: Result) -> None:
            mark = "[green]✔[/]" if res.ok else "[red]✖[/]"
            prog.console.print(f"{mark} {res.page.name or res.page.page_id}: {res.detail}")
            prog.update(task, completed=done)

        results = run_batch(pages, client, store, settings, message, link, photo, schedule_ts, on_step)
    good = sum(r.ok for r in results)
    ui.ok(f"Xong: {good}/{len(pages)} thành công" + (" (đã dừng sớm)" if len(results) < len(pages) else ""))


def cmd_recent(store: PageStore, client: GraphClient) -> None:
    pages = select_pages(store)
    if not pages:
        return
    try:
        with console.status("Đang tải bài viết..."):
            posts = client.recent_posts(pages[0])
    except GraphError as exc:
        ui.error(str(exc))
        return
    ui.posts_table(posts)


def cmd_export_remove(store: PageStore) -> None:
    action = Prompt.ask("Chọn", choices=["xuat", "xoa", "huy"], default="huy")
    if action == "xuat":
        path = Prompt.ask("Lưu vào file", default="data/export.json")
        with_token = Confirm.ask("Kèm token? (nhạy cảm)", default=False)
        n = store.export_json(path, include_token=with_token)
        ui.ok(f"Đã xuất {n} Page → {path}")
    elif action == "xoa":
        for p in select_pages(store):
            store.remove(p.page_id)
            ui.ok(f"Đã xóa {p.name or p.page_id}")


def cmd_settings(settings: Settings, client: GraphClient) -> None:
    console.print(f"[1] Dry-run: {'BẬT' if settings.dry_run else 'TẮT'}\n"
                  f"[2] Nghỉ giữa các Page: {settings.min_delay}-{settings.max_delay}s\n"
                  f"[3] Giới hạn bài/Page/ngày: {settings.daily_limit}\n"
                  f"[4] Proxy: {settings.proxy or '(không)'}\n"
                  f"[5] Phiên bản Graph API: {settings.graph_version}\n[0] Quay lại")
    c = Prompt.ask("Chọn", default="0")
    try:
        if c == "1":
            settings.dry_run = not settings.dry_run
        elif c == "2":
            settings.min_delay = float(Prompt.ask("Tối thiểu (s)", default=str(settings.min_delay)))
            settings.max_delay = max(settings.min_delay, float(Prompt.ask("Tối đa (s)", default=str(settings.max_delay))))
        elif c == "3":
            settings.daily_limit = max(1, int(Prompt.ask("Số bài", default=str(settings.daily_limit))))
        elif c == "4":
            settings.proxy = Prompt.ask("Proxy (Enter để xóa)", default="").strip()
            client.refresh()
        elif c == "5":
            settings.graph_version = Prompt.ask("Phiên bản", default=settings.graph_version).strip()
        else:
            return
    except ValueError:
        ui.error("Giá trị không hợp lệ.")
        return
    settings.save()
    ui.ok("Đã lưu cài đặt")


def main() -> None:
    ensure_dirs()
    settings = Settings.load()
    store = PageStore()
    client = GraphClient(settings)
    while True:
        try:
            console.clear()
            ui.banner(settings)
            ui.stats(store)
            choice = ui.menu()
            if choice == "0":
                break
            elif choice == "1":
                ui.pages_table(store.all(), store)
            elif choice == "2":
                cmd_add(store)
            elif choice == "3":
                cmd_user_token(store, client)
            elif choice == "4":
                cmd_import(store)
            elif choice == "5":
                cmd_check(store, client)
            elif choice == "6":
                cmd_post(store, client, settings)
            elif choice == "7":
                cmd_recent(store, client)
            elif choice == "8":
                cmd_export_remove(store)
            elif choice == "9":
                cmd_settings(settings, client)
            else:
                ui.warn("Lựa chọn không hợp lệ.")
            Prompt.ask("\nNhấn Enter để quay lại menu", default="")
        except KeyboardInterrupt:
            console.print()
            if Confirm.ask("Thoát PagePilot?", default=True):
                break
        except Exception as exc:  # noqa: BLE001
            log.exception("Lỗi không mong đợi")
            ui.error(f"Lỗi: {exc.__class__.__name__} (xem logs/)")
            Prompt.ask("Enter để tiếp tục", default="")
    store.save()
    console.print("[cyan]Tạm biệt![/]")


if __name__ == "__main__":
    main()
