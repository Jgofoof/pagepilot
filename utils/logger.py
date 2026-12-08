"""Log ra console (chỉ cảnh báo) và file theo ngày. Không bao giờ log token."""
from __future__ import annotations

import logging
from datetime import date

try:  # rich không có trong bản APK
    from rich.logging import RichHandler
except ImportError:  # pragma: no cover
    RichHandler = None

from config.settings import LOG_DIR


def get_logger(name: str = "pagepilot") -> logging.Logger:
    logger = logging.getLogger(name)
    if logger.handlers:
        return logger
    logger.setLevel(logging.INFO)
    LOG_DIR.mkdir(parents=True, exist_ok=True)
    fh = logging.FileHandler(LOG_DIR / f"{date.today():%Y-%m-%d}.log", encoding="utf-8")
    fh.setFormatter(logging.Formatter("%(asctime)s | %(levelname)s | %(message)s"))
    ch = RichHandler(show_path=False, show_time=False) if RichHandler else logging.StreamHandler()
    ch.setLevel(logging.WARNING)
    logger.addHandler(fh)
    logger.addHandler(ch)
    return logger
