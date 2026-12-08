"""Cấu hình ứng dụng, lưu tại data/config.json."""
from __future__ import annotations

import json
import os
from dataclasses import asdict, dataclass, fields
from pathlib import Path

BASE_DIR = Path(__file__).resolve().parent.parent
HOME_DIR = Path(os.environ.get("PAGEPILOT_HOME", BASE_DIR))  # Android: thư mục riêng của app
DATA_DIR = HOME_DIR / "data"
LOG_DIR = HOME_DIR / "logs"
CONFIG_FILE = DATA_DIR / "config.json"


@dataclass
class Settings:
    graph_version: str = "v21.0"   # đổi nếu Meta ngừng hỗ trợ phiên bản này
    dry_run: bool = True           # mặc định mô phỏng, tắt trong Cài đặt khi muốn gửi thật
    min_delay: float = 5.0         # giây nghỉ tối thiểu giữa 2 Page
    max_delay: float = 15.0        # giây nghỉ tối đa giữa 2 Page
    daily_limit: int = 10          # số bài tối đa / Page / ngày (chốt an toàn)
    timeout: int = 30
    max_retries: int = 3
    proxy: str = ""                # vd: http://host:port (socks5 cần requests[socks])

    @classmethod
    def load(cls) -> "Settings":
        try:
            raw = json.loads(CONFIG_FILE.read_text(encoding="utf-8"))
            names = {f.name for f in fields(cls)}
            return cls(**{k: v for k, v in raw.items() if k in names})
        except (OSError, ValueError, TypeError):
            return cls()

    def save(self) -> None:
        DATA_DIR.mkdir(parents=True, exist_ok=True)
        CONFIG_FILE.write_text(
            json.dumps(asdict(self), ensure_ascii=False, indent=2), encoding="utf-8"
        )


def ensure_dirs() -> None:
    """Tạo thư mục dữ liệu lần chạy đầu."""
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
