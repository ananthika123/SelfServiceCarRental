"""Structured logging configuration without exposing secrets."""

import logging
import sys


def configure_logging(level_name: str = "INFO") -> logging.Logger:
    """Configure root application logger."""
    level = getattr(logging, level_name.upper(), logging.INFO)
    logging.basicConfig(
        level=level,
        format="%(asctime)s | %(levelname)s | %(name)s | %(message)s",
        stream=sys.stdout,
        force=True,
    )
    # Prevent verbose third-party HTTP debug logs from exposing headers/tokens
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.getLogger("httpcore").setLevel(logging.WARNING)
    return logging.getLogger("fleetpass.api")
