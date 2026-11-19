"""Best-effort reachability checks for web handoff services."""
import socket


def service_reachable(host: str, timeout: float = 2.0) -> bool:
    try:
        with socket.create_connection((host, 443), timeout=timeout):
            return True
    except OSError:
        return False

