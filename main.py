"""Desktop entry point."""
import sys

from PySide6.QtWidgets import QApplication

from app.core.logger import configure_logging
from app.ui.main_window import MainWindow


def main() -> int:
    configure_logging()
    app = QApplication(sys.argv)
    window = MainWindow()
    window.apply_theme()
    window.show()
    return app.exec()


if __name__ == "__main__":
    raise SystemExit(main())

