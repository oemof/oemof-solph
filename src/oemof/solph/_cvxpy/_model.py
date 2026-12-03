# -*- coding: utf-8 -*-

"""The cvxpy model of a solph energy system.

SPDX-License-Identifier: MIT
"""

import numpy as np

from oemof.solph._cvxpy._store import LabelModel
from oemof.solph._cvxpy._store import Variable
from oemof.solph._linopy._model import LinopyModel


class CvxpyModel(LinopyModel):
    """An energy system optimisation model solved through cvxpy.

    The formulation is the one of :class:`~oemof.solph.LinopyModel`: the
    same block builders write variables and constraints as label arrays
    into a :class:`~oemof.solph._cvxpy._store.LabelModel` (available as
    ``model.linopy`` for the builders and the functions in
    :mod:`oemof.solph.constraints`). At :meth:`solve` they become a cvxpy
    problem with one variable vector and one sparse matrix constraint per
    constraint container, solved by any cvxpy solver that handles (MI)LPs
    ("highs" by default).

    Custom constraints can be added in two ways:

    * with the label API shared with the linopy backend, e.g.
      ``model.linopy.add_constraints(model.flow_var(a, b).sum() <= 60,
      name="limit")`` or the functions of :mod:`oemof.solph.constraints`;
    * as cvxpy constraints with :meth:`add_cvxpy_constraints`, using
      :meth:`cvxpy_var` to get the cvxpy expression of a variable.

    Parameters
    ----------
    energysystem : EnergySystem
    constraint_groups : list, optional
    auto_construct : bool
        Build the model on initialisation (default).
    """

    BACKEND = "cvxpy"

    def __init__(self, energysystem, **kwargs):
        self._cvxpy_callbacks = []
        self._problem = None
        super().__init__(energysystem, **kwargs)

    def _new_backend_model(self):
        return LabelModel()

    @property
    def store(self):
        """The label store (the same object as ``model.linopy``)."""
        return self.linopy

    # ------------------------------------------------------------------
    # cvxpy access
    # ------------------------------------------------------------------

    @property
    def x(self):
        """The cvxpy variable vector of the last built problem."""
        pending = self.__dict__.get("_pending_x")
        if pending is not None:
            return pending
        if self._problem is None:
            raise AttributeError("The cvxpy problem has not been built yet.")
        return self._problem.x

    @property
    def problem(self):
        """The ``cvxpy.Problem`` of the last solve (or None)."""
        return None if self._problem is None else self._problem.problem

    def cvxpy_var(self, variable, x=None):
        """The cvxpy expression of a variable (``model.flow``, a block
        variable ``model.<Block>.<var>``, an element or a slice of them),
        with the same shape. Meant for :meth:`add_cvxpy_constraints`."""
        import cvxpy as cp

        x = self.x if x is None else x
        if hasattr(variable, "variable") and not isinstance(
            variable, Variable
        ):
            variable = variable.variable
        labels = np.asarray(variable.labels.values)
        if labels.ndim == 0:
            return x[int(labels)]
        flat = x[labels.ravel()]
        if labels.ndim == 1:
            return flat
        return cp.reshape(flat, labels.shape, order="C")

    def add_cvxpy_constraints(self, callback):
        """Add cvxpy constraints: ``callback(model)`` returns a list of
        constraints on :meth:`cvxpy_var` expressions. It is called each
        time the cvxpy problem is built."""
        self._cvxpy_callbacks.append(callback)
        return self

    def _cvxpy_custom(self):
        """A function x -> custom cvxpy constraints, or None."""
        if not self._cvxpy_callbacks:
            return None

        def build(x):
            # cvxpy_var() uses the variable of the problem being built
            self._pending_x = x
            try:
                return [
                    c
                    for callback in self._cvxpy_callbacks
                    for c in callback(self)
                ]
            finally:
                self._pending_x = None

        return build

    # ------------------------------------------------------------------
    # solving
    # ------------------------------------------------------------------

    def solve(
        self,
        solver="highs",
        solver_io=None,
        allow_nonoptimal=False,
        duals=False,
        solve_kwargs=None,
        cmdline_options=None,
        persistent=False,
    ):
        """Solve the model with cvxpy; arguments as
        :meth:`oemof.solph.Model.solve`.

        Parameters
        ----------
        solver : str
            A cvxpy solver name ("highs", "scip", "gurobi", ...).
        solver_io : ignored
        cmdline_options : dict
            Solver options, passed to cvxpy's ``Problem.solve`` (for HiGHS
            by their HiGHS names, e.g. ``{"mip_rel_gap": 0.01}``).
        persistent : bool
            Keep the cvxpy problem for :meth:`resolve`.
        """
        from oemof.solph._cvxpy._solve import solve

        return solve(
            self,
            solver=solver,
            solver_io=solver_io,
            allow_nonoptimal=allow_nonoptimal,
            duals=duals,
            solve_kwargs=solve_kwargs,
            cmdline_options=cmdline_options,
            persistent=persistent,
        )

    def resolve(self, require_in_place=False):
        """Solve again after :meth:`update` or :meth:`rebuild`. If only
        costs, right-hand sides and bounds changed, the cvxpy problem of
        the last ``solve(..., persistent=True)`` is kept and only its
        parameters change (no new canonicalization); otherwise a new
        problem is built, or an error raised with `require_in_place`."""
        from oemof.solph._cvxpy._solve import resolve

        return resolve(self, require_in_place=require_in_place)

    def write(self, filename, io_options=None, **kwargs):
        """Write the problem to an LP or MPS file (format by suffix) via
        HiGHS."""
        import highspy

        store = self.linopy
        h = highspy.Highs()
        h.setOptionValue("output_flag", False)
        lower, upper = store.bounds()
        inf = highspy.kHighsInf
        h.addVars(
            store.n_vars,
            np.nan_to_num(lower, neginf=-inf, posinf=inf),
            np.nan_to_num(upper, neginf=-inf, posinf=inf),
        )
        costs, offset = store.cost_vector()
        h.changeColsCost(store.n_vars, np.arange(store.n_vars), costs)
        h.changeObjectiveOffset(offset + self._objective_constant)
        integer = store.integer_columns()
        if integer.size:
            h.changeColsIntegrality(
                integer.size,
                integer,
                np.full(integer.size, highspy.HighsVarType.kInteger),
            )
        for con in store.constraints.values():
            matrix = con.matrix(store.n_vars).tocsr()
            lo = np.where(con.signs == "<=", -inf, con.rhs)
            up = np.where(con.signs == ">=", inf, con.rhs)
            h.addRows(
                con.n_rows,
                lo,
                up,
                matrix.nnz,
                matrix.indptr[:-1],
                matrix.indices,
                matrix.data,
            )
        h.writeModel(str(filename))
        return str(filename)

    @property
    def rebuild_reason(self):
        """Why the last :meth:`resolve` built a new cvxpy problem (None:
        it changed parameters only)."""
        return getattr(self, "_last_rebuild_reason", None)


__all__ = ["CvxpyModel"]
