"""Application entry point for ذكرني (Dhikrni)."""

import sys
from PySide6.QtWidgets import QApplication

from zakerni.app import ZakerniAppController
from zakerni.logging_setup import configure_logging, install_exception_hook
from zakerni.single_instance import SingleInstanceGuard


def main() -> int:
    logger = configure_logging()
    install_exception_hook(logger)

    app = QApplication(sys.argv)
    app.setApplicationName("ذكرني")
    app.setOrganizationName("Zakerni")

    guard = SingleInstanceGuard()
    if not guard.acquire_or_notify():
        logger.info("Secondary launch detected; activated existing instance and exiting.")
        return 0

    try:
        controller = ZakerniAppController(app)
        guard.activation_requested.connect(controller.show_saved_passage)
        # On first start (or explicit manual launch), show the current passage quietly
        controller.show_saved_passage()
        exit_code = app.exec()
        return exit_code
    finally:
        guard.release()


if __name__ == "__main__":
    raise SystemExit(main())
