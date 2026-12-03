# -*- coding: utf-8 -*-

"""
SPDX-FileCopyrightText: oemof e.V. and contributors

SPDX-License-Identifier: MIT
"""

__version__ = "0.6.8a1"

from . import buses
from . import components
from . import constraints
from . import flows
from . import helpers
from . import processing
from . import views
from ._energy_system import EnergySystem
from ._groupings import GROUPINGS
from ._helpers import create_time_index
from ._models import Model
from ._options import Investment
from ._options import NonConvex
from ._plumbing import sequence
from ._results import Results
from .buses import Bus  # default Bus (for convenience)
from .flows import Flow  # default Flow (for convenience)


def __getattr__(name):
    # linopy is optional: import the backend only when it is asked for
    if name == "LinopyModel":
        from ._linopy import LinopyModel

        return LinopyModel
    if name == "CvxpyModel":
        from ._cvxpy import CvxpyModel

        return CvxpyModel
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "buses",
    "Bus",
    "components",
    "constraints",
    "flows",
    "Flow",
    "helpers",
    "processing",
    "Results",
    "views",
    "EnergySystem",
    "create_time_index",
    "GROUPINGS",
    "Model",
    "Investment",
    "NonConvex",
    "sequence",
]
