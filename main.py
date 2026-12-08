"""PagePilot - bản Android (Kivy). Dùng chung core/ với bản Termux (cli.py)."""
from __future__ import annotations

import os
import threading
import time
from datetime import datetime, timedelta
from pathlib import Path

from kivy.utils import platform

# Phải đặt TRƯỚC khi import config.settings: nơi lưu dữ liệu riêng của app.
if platform == "android":
    try:
        from android.storage import app_storage_path  # type: ignore
        os.environ["PAGEPILOT_HOME"] = app_storage_path()
    except Exception:  # noqa: BLE001
        os.environ.setdefault("PAGEPILOT_HOME", os.getcwd())
else:
    os.environ.setdefault("PAGEPILOT_HOME", str(Path.home() / ".pagepilot"))

from kivy.app import App
from kivy.clock import Clock
from kivy.core.window import Window
from kivy.lang import Builder
from kivy.metrics import dp
from kivy.properties import StringProperty
from kivy.uix.boxlayout import BoxLayout
from kivy.uix.checkbox import CheckBox
from kivy.uix.label import Label
from kivy.uix.popup import Popup
from kivy.uix.screenmanager import Screen

from config.settings import Settings, ensure_dirs
from core.graph_client import GraphClient, GraphError
from core.page_store import Page, PageStore
from core.publisher import run_batch

Window.softinput_mode = "below_target"  # bàn phím không che ô nhập

STATUS = {"live": "Live", "token_error": "Token lỗi", "unchecked": "Chưa kiểm tra"}


def popup(title: str, text: str) -> None:
    lbl = Label(text=text, halign="center", valign="middle")
    lbl.bind(size=lambda w, s: setattr(w, "text_size", s))
    Popup(title=title, content=lbl, size_hint=(0.85, 0.4)).open()


def run_bg(fn, done) -> None:
    """Chạy tác vụ mạng ở luồng nền, gọi done(kết_quả, lỗi) trên luồng giao diện."""
    def worker() -> None:
        res, err = None, None
        try:
            res = fn()
        except Exception as exc:  # noqa: BLE001
            err = exc
        Clock.schedule_once(lambda _dt: done(res, err))
    threading.Thread(target=worker, daemon=True).start()


def app() -> "PagePilotApp":
    return App.get_running_app()  # type: ignore[return-value]


class PagesScreen(Screen):
    def refresh(self) -> None:
        a = app()
        s = a.store.stats()
        self.ids.stats.text = "  |  ".join(f"{k}: {v}" for k, v in s.items())
        self.ids.rows.clear_widgets()
        for p in a.store.all():
            row = BoxLayout(size_hint_y=None, height=dp(64))
            cb = CheckBox(size_hint_x=None, width=dp(44), active=p.page_id in a.selected)
            cb.bind(active=lambda _w, v, pid=p.page_id: a.toggle(pid, v))
            info = (f"{p.name or p.page_id}\n{STATUS.get(p.status, p.status)} · {p.fans:,} fan · "
                    f"tag {p.tag} · hôm nay {a.store.today_count(p)}")
            lbl = Label(text=info, halign="left", valign="middle")
            lbl.bind(size=lambda w, sz: setattr(w, "text_size", (sz[0], None)))
            row.add_widget(cb)
            row.add_widget(lbl)
            self.ids.rows.add_widget(row)

    def select_all(self) -> None:
        a = app()
        a.selected = {p.page_id for p in a.store.all()}
        self.refresh()

    def check(self) -> None:
        a = app()
        pages = [p for p in a.store.all() if p.page_id in a.selected] or a.store.all()
        if not pages:
            popup("Chưa có Page", "Hãy thêm Page ở tab Thêm.")
            return

        def work() -> None:
            now = datetime.now().strftime("%Y-%m-%d %H:%M")
            for p in pages:
                try:
                    info = a.client.check_page(p)
                    a.store.update(p.page_id, status="live", last_checked=now, name=info.get("name") or p.name,
                                   fans=int(info.get("fan_count") or info.get("followers_count") or 0))
                except GraphError as exc:
                    a.store.update(p.page_id, last_checked=now,
                                   status="token_error" if exc.is_token_error else "unchecked")
                time.sleep(0.4)

        def done(_res, err) -> None:
            self.refresh()
            popup("Lỗi" if err else "Xong", str(err) if err else f"Đã kiểm tra {len(pages)} Page")

        run_bg(work, done)

    def remove(self) -> None:
        a = app()
        ids = list(a.selected)
        for pid in ids:
            a.store.remove(pid)
        a.selected.clear()
        self.refresh()
        popup("Đã xóa", f"Xóa {len(ids)} Page")


class AddScreen(Screen):
    def save_manual(self) -> None:
        pid, token = self.ids.pid.text.strip(), self.ids.token.text.strip()
        if not pid or not token:
            popup("Thiếu dữ liệu", "Cần Page ID và token.")
            return
        app().store.upsert(Page(page_id=pid, token=token, name=self.ids.name.text.strip() or pid,
                                tag=self.ids.tag.text.strip() or "default"))
        self.ids.pid.text = self.ids.token.text = self.ids.name.text = ""
        popup("Đã lưu", "Đã thêm Page.")

    def fetch(self) -> None:
        a = app()
        token = self.ids.utoken.text.strip()
        tag = self.ids.utag.text.strip() or "default"
        if not token:
            popup("Thiếu token", "Dán User Access Token.")
            return

        def work() -> int:
            items = a.client.list_managed_pages(token)
            for it in items:
                if it.get("id") and it.get("access_token"):
                    a.store.upsert(Page(page_id=it["id"], name=it.get("name", it["id"]),
                                        token=it["access_token"], tag=tag), save=False)
            a.store.save()
            return len(items)

        def done(res, err) -> None:
            if err:
                popup("Lỗi", str(err))
            else:
                self.ids.utoken.text = ""
                popup("Xong", f"Đã nhập {res} Page.")

        run_bg(work, done)


class PostScreen(Screen):
    busy = False

    def update_target(self) -> None:
        a = app()
        n = sum(p.page_id in a.selected for p in a.store.all())
        self.ids.target.text = f"Đang chọn {n} Page (chọn ở tab Page)"

    def _log(self, line: str) -> None:
        Clock.schedule_once(lambda _dt: setattr(self.ids.log, "text", self.ids.log.text + line + "\n"))

    def post(self) -> None:
        a = app()
        if self.busy:
            return
        pages = [p for p in a.store.all() if p.page_id in a.selected]
        msg, link, photo = self.ids.msg.text.strip(), self.ids.link.text.strip() or None, self.ids.photo.text.strip() or None
        if not pages:
            popup("Chưa chọn Page", "Vào tab Page và tick các Page cần đăng.")
            return
        if not (msg or link or photo):
            popup("Bài trống", "Nhập nội dung, link hoặc ảnh.")
            return
        if photo and not photo.startswith(("http://", "https://")) and not Path(photo).is_file():
            popup("Không thấy ảnh", "Dùng URL ảnh, hoặc đường dẫn file hợp lệ.")
            return
        ts = None
        when = self.ids.when.text.strip()
        if when:
            try:
                dt = datetime.strptime(when, "%Y-%m-%d %H:%M")
            except ValueError:
                popup("Sai giờ", "Định dạng: YYYY-MM-DD HH:MM")
                return
            now = datetime.now()
            if dt < now + timedelta(minutes=11) or dt > now + timedelta(days=29):
                popup("Sai giờ", "Facebook chỉ cho hẹn từ 10 phút đến 30 ngày tới.")
                return
            ts = dt.timestamp()
        self.busy = True
        self.ids.log.text = ""
        self.ids.go.disabled = True

        def on_step(done: int, total: int, res) -> None:
            self._log(f"[{done}/{total}] {'OK' if res.ok else 'LỖI'} {res.page.name or res.page.page_id}: {res.detail}")

        def work():
            return run_batch(pages, a.client, a.store, a.settings, msg, link, photo, ts, on_step)

        def done(res, err) -> None:
            self.busy = False
            self.ids.go.disabled = False
            self._log(f"Lỗi: {err}" if err else f"Xong: {sum(r.ok for r in res)}/{len(pages)} thành công")

        run_bg(work, done)


class SettingsScreen(Screen):
    def load(self) -> None:
        s = app().settings
        self.ids.dry.active = s.dry_run
        self.ids.dmin.text, self.ids.dmax.text = str(s.min_delay), str(s.max_delay)
        self.ids.limit.text, self.ids.proxy.text, self.ids.ver.text = str(s.daily_limit), s.proxy, s.graph_version

    def save(self) -> None:
        a = app()
        try:
            a.settings.min_delay = float(self.ids.dmin.text)
            a.settings.max_delay = max(a.settings.min_delay, float(self.ids.dmax.text))
            a.settings.daily_limit = max(1, int(self.ids.limit.text))
        except ValueError:
            popup("Sai giá trị", "Kiểm tra lại các ô số.")
            return
        a.settings.dry_run = self.ids.dry.active
        a.settings.proxy = self.ids.proxy.text.strip()
        a.settings.graph_version = self.ids.ver.text.strip() or "v21.0"
        a.settings.save()
        a.client.refresh()
        a.update_banner()
        popup("Đã lưu", "Cài đặt đã được lưu.")


KV = """
#:import dp kivy.metrics.dp

<Btn@Button>:
    size_hint_y: None
    height: dp(46)

<Field@TextInput>:
    size_hint_y: None
    height: dp(44)
    multiline: False
    write_tab: False

<Lbl@Label>:
    size_hint_y: None
    height: dp(28)
    halign: 'left'
    valign: 'middle'
    text_size: self.width, None

<PagesScreen>:
    on_pre_enter: root.refresh()
    BoxLayout:
        orientation: 'vertical'
        padding: dp(8)
        spacing: dp(6)
        Label:
            id: stats
            size_hint_y: None
            height: dp(36)
            font_size: dp(12)
        ScrollView:
            BoxLayout:
                id: rows
                orientation: 'vertical'
                size_hint_y: None
                height: self.minimum_height
                spacing: dp(4)
        BoxLayout:
            size_hint_y: None
            height: dp(46)
            spacing: dp(6)
            Btn:
                text: 'Chọn tất cả'
                on_release: root.select_all()
            Btn:
                text: 'Kiểm tra'
                on_release: root.check()
            Btn:
                text: 'Xóa'
                on_release: root.remove()

<AddScreen>:
    ScrollView:
        BoxLayout:
            orientation: 'vertical'
            size_hint_y: None
            height: self.minimum_height
            padding: dp(10)
            spacing: dp(8)
            Lbl:
                text: 'Thêm Page thủ công'
                bold: True
            Field:
                id: pid
                hint_text: 'Page ID'
            Field:
                id: token
                hint_text: 'Page Access Token'
                password: True
            Field:
                id: name
                hint_text: 'Tên gợi nhớ'
            Field:
                id: tag
                hint_text: 'Tag / nhóm'
                text: 'default'
            Btn:
                text: 'Lưu Page'
                on_release: root.save_manual()
            Lbl:
                text: 'Hoặc lấy mọi Page từ User token'
                bold: True
            Field:
                id: utoken
                hint_text: 'User Access Token (long-lived)'
                password: True
            Field:
                id: utag
                hint_text: 'Tag cho các Page'
                text: 'default'
            Btn:
                text: 'Lấy Page tự động'
                on_release: root.fetch()

<PostScreen>:
    on_pre_enter: root.update_target()
    ScrollView:
        BoxLayout:
            orientation: 'vertical'
            size_hint_y: None
            height: self.minimum_height
            padding: dp(10)
            spacing: dp(8)
            Lbl:
                id: target
                bold: True
            TextInput:
                id: msg
                hint_text: 'Nội dung bài viết'
                size_hint_y: None
                height: dp(150)
            Field:
                id: link
                hint_text: 'Link đính kèm (tùy chọn)'
            Field:
                id: photo
                hint_text: 'Ảnh: URL (khuyên dùng) hoặc đường dẫn file'
            Field:
                id: when
                hint_text: 'Hẹn giờ: YYYY-MM-DD HH:MM (trống = đăng ngay)'
            Btn:
                id: go
                text: 'Đăng lên các Page đã chọn'
                on_release: root.post()
            Label:
                id: log
                size_hint_y: None
                height: max(self.texture_size[1], dp(40))
                text_size: self.width, None
                halign: 'left'
                valign: 'top'

<SettingsScreen>:
    on_pre_enter: root.load()
    ScrollView:
        BoxLayout:
            orientation: 'vertical'
            size_hint_y: None
            height: self.minimum_height
            padding: dp(10)
            spacing: dp(8)
            BoxLayout:
                size_hint_y: None
                height: dp(44)
                Label:
                    text: 'Dry-run (mô phỏng, không gửi thật)'
                    halign: 'left'
                    text_size: self.size
                    valign: 'middle'
                Switch:
                    id: dry
            Field:
                id: dmin
                hint_text: 'Nghỉ tối thiểu giữa 2 Page (giây)'
                input_filter: 'float'
            Field:
                id: dmax
                hint_text: 'Nghỉ tối đa (giây)'
                input_filter: 'float'
            Field:
                id: limit
                hint_text: 'Giới hạn bài / Page / ngày'
                input_filter: 'int'
            Field:
                id: proxy
                hint_text: 'Proxy http://host:port (tùy chọn)'
            Field:
                id: ver
                hint_text: 'Phiên bản Graph API (vd v21.0)'
            Btn:
                text: 'Lưu cài đặt'
                on_release: root.save()

BoxLayout:
    orientation: 'vertical'
    Label:
        text: app.banner
        size_hint_y: None
        height: dp(34)
        bold: True
        color: (1, 0.85, 0.2, 1) if 'DRY' in app.banner else (0.3, 1, 0.4, 1)
    ScreenManager:
        id: sm
        PagesScreen:
            name: 'pages'
        AddScreen:
            name: 'add'
        PostScreen:
            name: 'post'
        SettingsScreen:
            name: 'settings'
    BoxLayout:
        size_hint_y: None
        height: dp(50)
        Button:
            text: 'Page'
            on_release: sm.current = 'pages'
        Button:
            text: 'Thêm'
            on_release: sm.current = 'add'
        Button:
            text: 'Đăng'
            on_release: sm.current = 'post'
        Button:
            text: 'Cài đặt'
            on_release: sm.current = 'settings'
"""


class PagePilotApp(App):
    banner = StringProperty("")
    title = "PagePilot"

    def build(self):
        ensure_dirs()
        self.settings = Settings.load()
        self.store = PageStore()
        self.client = GraphClient(self.settings)
        self.selected: set[str] = set()
        self.update_banner()
        return Builder.load_string(KV)

    def update_banner(self) -> None:
        self.banner = "DRY-RUN (mô phỏng, không gửi thật)" if self.settings.dry_run else "LIVE (gửi thật)"

    def toggle(self, page_id: str, on: bool) -> None:
        (self.selected.add if on else self.selected.discard)(page_id)

    def on_start(self) -> None:
        self.root.ids.sm.get_screen("pages").refresh()


if __name__ == "__main__":
    PagePilotApp().run()
