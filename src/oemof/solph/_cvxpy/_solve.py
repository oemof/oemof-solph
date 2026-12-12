# -*- coding: utf-8 -*-

"""The cvxpy problem of a CvxpyModel and solving it.

The problem has one variable vector ``x`` (one column per label, integer
columns marked) and one matrix constraint per constraint container and
sign, ``A @ x == b``, ``A @ x <= b`` or ``A @ x >= b``. Costs and
right-hand sides are cvxpy ``Parameter``s: after
:meth:`CvxpyModel.update`, a re-solve that changes only those keeps the
problem and its cached canonicalization (cvxpy's DPP). The variable bounds
are constants: cvxpy does not treat a problem with parametrised bounds and
parametrised costs as DPP (it would canonicalize it again on every solve).
A change of a bound, of a coefficient in a constraint or of the structure
creates a new problem.

SPDX-License-Identifier: MIT
"""

import time
import warnings

import numpy as np
import pandas as pd

from oemof.solph._linopy._solve import _finish

# solve_kwargs of the Pyomo backend: their cvxpy keyword or solver option
_SOLVE_KWARGS = {
    "timelimit": {"HIGHS": "time_limit", "GUROBI": "TimeLimit"},
}

# cvxpy status -> (status, termination condition) as the other backends
_STATUS = {
    "optimal": ("ok", "optimal"),
    "optimal_inaccurate": ("warning", "suboptimal"),
    "infeasible": ("warning", "infeasible"),
    "infeasible_inaccurate": ("warning", "infeasible"),
    "unbounded": ("warning", "unbounded"),
    "unbounded_inaccurate": ("warning", "unbounded"),
    "infeasible_or_unbounded": ("warning", "infeasible_or_unbounded"),
    "user_limit": ("warning", "time_limit"),
    "solver_error": ("error", "error"),
}


def _sign_groups(con):
    for sign in ("=", "<=", ">="):
        rows = np.flatnonzero(con.signs == sign)
        if rows.size:
            yield sign, rows


class CvxpyProblem:
    """The cvxpy problem of a :class:`~oemof.solph._cvxpy._store.LabelModel`
    and what is needed to update it in place."""

    def __init__(self, store, custom=None):
        import cvxpy as cp

        self.n_vars = store.n_vars
        self.lower, self.upper = store.bounds()
        self.integer = store.integer_columns()
        self.x = cp.Variable(
            self.n_vars,
            bounds=[self.lower, self.upper],
            integer=(self.integer,) if self.integer.size else False,
        )
        costs, _ = store.cost_vector()
        self.costs = cp.Parameter(self.n_vars, value=costs)
        self.rows = {}  # (container, sign) -> (rows, constraint, rhs, A)
        constraints = []
        for name, con in store.constraints.items():
            matrix = con.matrix(self.n_vars)
            for sign, rows in _sign_groups(con):
                a = matrix[rows]
                rhs = cp.Parameter(rows.size, value=con.rhs[rows])
                lhs = a @ self.x
                if sign == "=":
                    constraint = lhs == rhs
                elif sign == "<=":
                    constraint = lhs <= rhs
                else:
                    constraint = lhs >= rhs
                constraints.append(constraint)
                self.rows[name, sign] = (rows, constraint, rhs, a)
        self.custom = list(custom(self.x)) if custom is not None else []
        self.problem = cp.Problem(
            cp.Minimize(self.costs @ self.x), constraints + self.custom
        )

    def compare(self, store):
        """None if `store` differs from this problem only in costs,
        right-hand sides and bounds, else the reason why not."""
        if store.n_vars != self.n_vars:
            return "number of variables"
        if not np.array_equal(store.integer_columns(), self.integer):
            return "integer variables"
        lower, upper = store.bounds()
        if not (
            np.array_equal(lower, self.lower)
            and np.array_equal(upper, self.upper)
        ):
            return "bounds"
        keys = set()
        for name, con in store.constraints.items():
            matrix = None
            for sign, rows in _sign_groups(con):
                keys.add((name, sign))
                if (name, sign) not in self.rows:
                    return f"constraint {name} ({sign})"
                old_rows, _, _, old = self.rows[name, sign]
                if not np.array_equal(rows, old_rows):
                    return f"rows of {name}"
                if matrix is None:
                    matrix = con.matrix(self.n_vars)
                new = matrix[rows]
                if (
                    new.nnz != old.nnz
                    or not np.array_equal(new.indptr, old.indptr)
                    or not np.array_equal(new.indices, old.indices)
                    or not np.array_equal(new.data, old.data)
                ):
                    return f"coefficients of {name}"
        if keys != set(self.rows):
            return "constraints"
        return None

    def set_parameters(self, store):
        self.costs.value = store.cost_vector()[0]
        for name, con in store.constraints.items():
            for sign, rows in _sign_groups(con):
                self.rows[name, sign][2].value = con.rhs[rows]

    def solve(self, solver, options, verbose, warm_start=False):
        self.problem.solve(
            solver=solver, verbose=verbose, warm_start=warm_start, **options
        )
        return self.problem

    def assign(self, store):
        """Primal values and row duals (in the solver's sign convention,
        as linopy reports them) into the store."""
        problem = self.problem
        store.solution = (
            np.array(self.x.value, dtype=float)
            if self.x.value is not None
            else None
        )
        if store.solution is not None and self.integer.size:
            # integer columns within the solver's tolerance, as integers
            store.solution[self.integer] = np.round(
                store.solution[self.integer]
            )
        costs, constant = store.cost_vector()
        store.objective_value = (
            float(costs @ store.solution)
            if store.solution is not None
            else None
        )
        for name, con in store.constraints.items():
            con._dual = None
            duals = np.full(con.n_rows, np.nan)
            found = False
            for sign, rows in _sign_groups(con):
                value = self.rows[name, sign][1].dual_value
                if value is None:
                    continue
                found = True
                # cvxpy's multipliers are -(solver row duals) for = and <=
                duals[rows] = (-1.0 if sign != ">=" else 1.0) * np.asarray(
                    value, dtype=float
                ).ravel()
            if found:
                con._dual = duals
        return problem


def _solver_name(solver):
    return solver.upper()


# solver options that silence the solver unless tee=True
_QUIET_OPTIONS = {"HIGHS": {"output_flag": False}}


def _translate(solver, solve_kwargs, options):
    for key, value in solve_kwargs.items():
        target = _SOLVE_KWARGS.get(key, {}).get(solver)
        if target is not None:
            options.setdefault(target, value)
        elif key == "symbolic_solver_labels":
            continue
        else:
            warnings.warn(
                f"solve_kwargs '{key}' has no equivalent for '{solver}' in "
                "the cvxpy backend and is passed to cvxpy unchanged.",
                UserWarning,
            )
            options[key] = value


def solve(
    model,
    solver="highs",
    solver_io=None,
    allow_nonoptimal=False,
    duals=False,
    solve_kwargs=None,
    cmdline_options=None,
    persistent=False,
):
    """Solve `model` with cvxpy; see :meth:`CvxpyModel.solve`."""
    solve_kwargs = dict(solve_kwargs or {})
    options = dict(cmdline_options or {})
    tee = bool(solve_kwargs.pop("tee", False))
    name = _solver_name(solver)
    _translate(name, solve_kwargs, options)
    if not tee:
        for key, value in _QUIET_OPTIONS.get(name, {}).items():
            options.setdefault(key, value)
    if duals:
        model.dual = True
        model.rc = True
    model._solve_settings = {
        "solver": solver,
        "allow_nonoptimal": allow_nonoptimal,
        "cvxpy_solver": name,
        "options": options,
        "tee": tee,
    }
    start = time.perf_counter()
    problem = CvxpyProblem(model.linopy, model._cvxpy_custom())
    problem.solve(name, options, tee)
    model._problem = problem
    model._persistent = problem if persistent else None
    model._last_rebuild_reason = "first solve"
    return _finish_cvxpy(model, problem, time.perf_counter() - start)


def resolve(model, require_in_place=False):
    """Solve again after :meth:`CvxpyModel.update`: reuse the problem of
    the last ``solve(..., persistent=True)`` if only costs, right-hand
    sides and bounds changed."""
    problem = getattr(model, "_persistent", None)
    if problem is None:
        msg = "resolve() needs a previous solve(..., persistent=True)."
        raise RuntimeError(msg)
    settings = model._solve_settings
    start = time.perf_counter()
    reason = problem.compare(model.linopy)
    if reason is None and problem.custom:
        reason = "custom cvxpy constraints"
    if reason is None:
        problem.set_parameters(model.linopy)
    else:
        if require_in_place:
            raise RuntimeError(f"Cannot update in place: {reason} changed.")
        problem = CvxpyProblem(model.linopy, model._cvxpy_custom())
        model._persistent = problem
    model._last_rebuild_reason = reason
    model._problem = problem
    # cvxpy creates a new solver object; warm start from the last solution
    problem.solve(
        settings["cvxpy_solver"],
        settings["options"],
        settings["tee"],
        warm_start=True,
    )
    return _finish_cvxpy(model, problem, time.perf_counter() - start)


def _finish_cvxpy(model, problem, wallclock):
    problem.assign(model.linopy)
    status, condition = _STATUS.get(
        problem.problem.status, ("error", str(problem.problem.status))
    )
    stats = problem.problem.solver_stats
    model._solver_stats = stats
    if status == "ok" and model.linopy.solution is None:
        status, condition = "warning", "no solution"
    return _finish(model, status, condition, wallclock)


def solver_info(model):
    """MIP gap and bound of the last solve, if the solver reports them."""
    stats = getattr(model, "_solver_stats", None)
    info = getattr(stats, "extra_stats", None)
    out = {}
    for key in ("mip_gap", "mip_dual_bound"):
        value = getattr(info, key, None)
        if value is not None:
            out[key] = float(value)
    return pd.Series(out, dtype=float)
