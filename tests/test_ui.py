from __future__ import annotations

from unittest.mock import patch

from app.ui.main_window import MainWindow


def test_window_starts_with_postgres_offline(qtbot):
    with patch("app.ui.main_window.test_connection", return_value=(False, "test unavailable")):
        window = MainWindow()
        qtbot.addWidget(window)
        assert "Offline" in window.db_status.text()
        assert window.navigation.count() == 8
        window.close()

