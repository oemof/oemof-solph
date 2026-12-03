# -*- coding: utf-8 -*-

"""Experimental cvxpy backend for oemof.solph.

:class:`CvxpyModel` builds the problem of an
:class:`~oemof.solph.EnergySystem` with the block builders of the linopy
backend (:mod:`oemof.solph._linopy`), on a numpy label store instead of a
linopy model, and solves it through `cvxpy <https://www.cvxpy.org>`_.
Requires ``cvxpy`` (and ``xarray``, which the builders use); linopy itself
is not needed.

SPDX-License-Identifier: MIT
"""

from oemof.solph._cvxpy._model import CvxpyModel
from oemof.solph._linopy import builders  # noqa: F401  (registers builders)

__all__ = ["CvxpyModel"]
