"""Centralized logging configuration.

Instead of scattering `print()` calls across modules, using Python's built-in
`logging` module gives us timestamps, log levels (DEBUG/INFO/WARNING/ERROR),
and module names automatically.
"""

from __future__ import annotations

import logging
import sys


def configure_logging(level: str = "INFO") -> None:
    """Configure root logging with a clean, readable format."""
    numeric_level = getattr(logging, level.upper(), logging.INFO)
    logging.basicConfig(
        level=numeric_level,
        format="%(asctime)s | %(levelname)-8s | %(name)s | %(message)s",
        datefmt="%H:%M:%S",
        stream=sys.stdout,
        force=True,
    )
