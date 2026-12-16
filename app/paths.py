"""URL paths that more than one module needs to name."""

from typing import Final

HEALTH_PATH: Final = "/api/health"
READY_PATH: Final = "/api/ready"
PROBE_PATHS: Final = frozenset({HEALTH_PATH, READY_PATH})
FAVICON_PATH: Final = "/favicon.ico"
HOOKS_PATH: Final = "/api/v1/hooks"
