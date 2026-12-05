"""Local rotating file logger and unhandled exception hook."""

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from zakerni.paths import log_file_path


def configure_logging(data_dir: Path | None = None) -> logging.Logger:
    logger = logging.getLogger("zakerni")
    if logger.handlers:
        return logger

    logger.setLevel(logging.INFO)
    log_path = log_file_path(data_dir)
    handler = RotatingFileHandler(
        log_path, maxBytes=512 * 1024, backupCount=3, encoding="utf-8"
    )
    formatter = logging.Formatter(
        "%(asctime)s [%(levelname)s] %(name)s: %(message)s",
        datefmt="%Y-%m-%d %H:%M:%S",
    )
    handler.setFormatter(formatter)
    logger.addHandler(handler)
    return logger


def install_exception_hook(logger: logging.Logger) -> None:
    """Log uncaught exceptions so the app never crashes silently."""
    prev_hook = sys.excepthook

    def _hook(exc_type, exc_value, exc_tb):
        if issubclass(exc_type, KeyboardInterrupt):
            prev_hook(exc_type, exc_value, exc_tb)
            return
        logger.critical("Unhandled exception", exc_info=(exc_type, exc_value, exc_tb))
        prev_hook(exc_type, exc_value, exc_tb)

    sys.excepthook = _hook
