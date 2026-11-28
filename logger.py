import logging
from logging.handlers import RotatingFileHandler
from pathlib import Path
import os
from typing import Optional

BASE_DIR = Path(__file__).resolve().parent
LOG_DIR = BASE_DIR / "logs"
LOG_FILE = LOG_DIR / "app.log"

def get_logger(name: str = "app", log_file: Path = LOG_FILE) -> logging.Logger:
    """Mengembalikan logger yang sudah dikonfigurasi untuk menulis ke file."""
    logger = logging.getLogger(name)
    logger.setLevel(logging.DEBUG)

    # Cegah duplikasi handler jika get_logger() dipanggil berkali-kali
    if logger.handlers:
        return logger

    log_file.parent.mkdir(parents=True, exist_ok=True)

    formatter = logging.Formatter(
        fmt="%(asctime)s | %(levelname)-8s | %(name)s | %(filename)s:%(lineno)d | %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )

    file_handler = RotatingFileHandler(
        filename=log_file,
        maxBytes=1_000_000,  # ~1 MB per file log
        backupCount=5,       # Simpan maksimal 5 file cadangan
        encoding="utf-8",
    )
    file_handler.setLevel(logging.INFO)
    file_handler.setFormatter(formatter)

    console_handler = logging.StreamHandler()
    console_handler.setLevel(logging.ERROR)
    console_handler.setFormatter(formatter)

    logger.addHandler(file_handler)
    logger.addHandler(console_handler)
    logger.propagate = False

    return logger


def log_exception(
    exc: BaseException,
    context: str = "Terjadi kesalahan",
    logger_name: str = "app",
    extra_data: Optional[dict] = None,
) -> None:
    """Mencatat exception beserta traceback penuh ke file log."""
    logger = get_logger(logger_name)
    detail = f" | data={extra_data}" if extra_data else ""
    logger.error("%s: %s%s", context, exc, detail, exc_info=True)