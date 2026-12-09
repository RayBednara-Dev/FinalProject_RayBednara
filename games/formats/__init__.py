"""
INF601 - Advanced Programming in Python
Ray Bednara
Final Project

Importing this package registers every scoring format. To add a format, write
a GameFormat subclass decorated with @register in a new module and import the
module below.
"""
# Each import registers that module's formats. The import order is the order
# formats are listed on the game setup page, so keep stroke play first.
from . import stroke  # noqa: F401, I001
from . import stableford  # noqa: F401
from . import skins  # noqa: F401
from . import match  # noqa: F401
from . import team  # noqa: F401
from . import wolf  # noqa: F401
from . import vegas  # noqa: F401
from . import bingo_bango_bongo  # noqa: F401
from .base import (  # noqa: F401
    REGISTRY,
    DecisionField,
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
