"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Importing this package registers every scoring format. To add a format, write
a GameFormat subclass decorated with @register in a new module and import the
module below.
"""
from . import stroke  # noqa: F401  (registers the format)
from .base import (  # noqa: F401
    REGISTRY,
    FormatResult,
    GameFormat,
    HoleInfo,
    Option,
    PlayerInfo,
    Row,
    ScoreContext,
    TeamInfo,
    all_formats,
    get_format,
)
