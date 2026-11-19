"""Application logging without raw credential values."""
import logging
from pathlib import Path

from app.core.config import APP_HOME, load_settings
from app.core.security import redact


class RedactionFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.msg = redact(record.getMessage())
        record.args = ()
        return True


def configure_logging() -> Path:
    path = Path(load_settings().get("log_dir") or APP_HOME / "logs")
    path.mkdir(parents=True, exist_ok=True)
    log_file = path / "app.log"
    handler = logging.FileHandler(log_file, encoding="utf-8")
    handler.addFilter(RedactionFilter())
    handler.setFormatter(logging.Formatter("%(asctime)s %(levelname)s %(name)s %(message)s"))
    logging.basicConfig(level=logging.INFO, handlers=[handler])
    return log_file

