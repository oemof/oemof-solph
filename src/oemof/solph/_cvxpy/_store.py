# -*- coding: utf-8 -*-

"""The label store the linopy builders write into for the cvxpy backend.

The builders of :mod:`oemof.solph._linopy` describe the problem with
integer variable labels: a variable is an array of labels, a linear
expression a pair of arrays (labels, coefficients) with a term axis, and
label -1 means "no term". :class:`LabelModel` implements the part of the
``linopy.Model`` API those builders use (``add_variables``,
``add_constraints``, ``add_objective``, the expression helpers) on plain
numpy arrays, so that every block builder works unchanged. The label of a
variable element is its position in the single cvxpy variable vector of
:class:`~oemof.solph.CvxpyModel`, and every constraint container becomes
one sparse matrix, see :mod:`oemof.solph._cvxpy._solve`.

Expressions combine by dimension name, as in xarray, but positionally:
the builders never rely on coordinate alignment.

SPDX-License-Identifier: MIT
"""

from types import SimpleNamespace

import numpy as np
import pandas as pd
import scipy.sparse as sp
import xarray as xr

_SIGNS = {"=": "=", "==": "=", "<=": "<=", ">=": ">="}


def _sign(sign):
    try:
        return _SIGNS[sign]
    except KeyError:
        raise ValueError(f"Unknown constraint sign {sign!r}.") from None


def _aligned(value, dims, shape):
    """`value` (scalar, numpy array or DataArray) broadcast to `shape` with
    the dimensions `dims`."""
    if isinstance(value, xr.DataArray):
        missing = [d for d in value.dims if d not in dims]
        if missing:
            msg = f"Dimensions {missing} are not in the expression {dims}."
            raise ValueError(msg)
        order = [d for d in dims if d in value.dims]
        data = value.transpose(*order).values
        index = tuple(
            slice(None) if d in value.dims else np.newaxis for d in dims
        )
        return np.broadcast_to(data[index], shape)
    return np.broadcast_to(np.asarray(value), shape)


class _Labels:
    """``variable.labels``: ``.values`` is the label array."""

    def __init__(self, values, dims, coords):
        self.values = values
        self.dims = dims
        self.coords = coords
        self.shape = values.shape


class _Dual:
    def __init__(self, values):
        self.values = values


class _Coords(dict):
    """Coordinates by dimension name (as xarray's ``.coords``)."""


class Variable:
    """A container of variables: labels with dimension names."""

    # numpy arrays defer to the reflected operators (array * variable)
    __array_ufunc__ = None

    def __init__(self, model, name, labels, dims, coords):
        self.model = model
        self.name = name
        self._labels = labels
        self.dims = tuple(dims)
        self.coords = _Coords(coords)

    @property
    def labels(self):
        return _Labels(self._labels, self.dims, self.coords)

    @property
    def shape(self):
        return self._labels.shape

    @property
    def ndim(self):
        return self._labels.ndim

    @property
    def sizes(self):
        return dict(zip(self.dims, self.shape))

    @property
    def solution(self):
        values = self.model.values_of(self._labels)
        return xr.DataArray(values, dims=self.dims, coords=dict(self.coords))

    def to_linexpr(self, coefficient=1.0):
        return LinExpr(
            self.model,
            self._labels[..., None],
            np.broadcast_to(np.asarray(coefficient, dtype=float), self.shape)[
                ..., None
            ].copy(),
            np.zeros(self.shape),
            self.dims,
            self.coords,
        )

    def isel(self, indexers=None, drop=False, **kwargs):
        labels, dims, coords = _isel(
            self._labels, self.dims, self.coords, indexers, kwargs
        )
        return Variable(self.model, self.name, labels, dims, coords)

    def shift(self, **shifts):
        return self.to_linexpr().shift(**shifts)

    def sum(self, dim=None):
        return self.to_linexpr().sum(dim)

    def relax(self):
        """Make the variables continuous (keeping 0/1 bounds of binaries)."""
        self.model.relax(self.name)

    # arithmetic: through the expression
    def __add__(self, other):
        return self.to_linexpr() + other

    __radd__ = __add__

    def __sub__(self, other):
        return self.to_linexpr() - other

    def __rsub__(self, other):
        return (-self.to_linexpr()) + other

    def __neg__(self):
        return self.to_linexpr(-1.0)

    def __mul__(self, other):
        return self.to_linexpr() * other

    __rmul__ = __mul__

    def __truediv__(self, other):
        return self.to_linexpr() * (1.0 / np.asarray(other, dtype=float))

    def __le__(self, other):
        return self.to_linexpr() <= other

    def __ge__(self, other):
        return self.to_linexpr() >= other

    def __eq__(self, other):
        return self.to_linexpr() == other

    __hash__ = object.__hash__

    def __repr__(self):
        return f"Variable {self.name!r} {self.sizes}"


def _isel(array, dims, coords, indexers, kwargs):
    """Select by position along named dimensions; an integer drops the
    dimension, a slice or array keeps it."""
    selection = dict(indexers or {}, **kwargs)
    index = []
    new_dims = []
    new_coords = {}
    for axis, d in enumerate(dims):
        if d not in selection:
            index.append(slice(None))
            new_dims.append(d)
            if d in coords:
                new_coords[d] = coords[d]
            continue
        sel = selection[d]
        index.append(sel)
        if np.ndim(sel) == 0 and not isinstance(sel, slice):
            continue
        new_dims.append(d)
        if d in coords:
            new_coords[d] = np.asarray(coords[d])[sel]
    unknown = set(selection) - set(dims)
    if unknown:
        raise KeyError(f"No dimension(s) {sorted(unknown)} in {dims}.")
    return array[tuple(index)], tuple(new_dims), new_coords


class LinExpr:
    """Linear expression: labels and coefficients with a trailing term
    axis (label -1 = no term) and a constant, over named dimensions."""

    __array_ufunc__ = None

    def __init__(self, model, labels, coeffs, const, dims, coords=None):
        self.model = model
        self.vars = labels
        self.coeffs = coeffs
        self.const = const
        self.dims = tuple(dims)
        self.coords = _Coords(
            coords
            if coords is not None
            else {d: np.arange(n) for d, n in zip(dims, labels.shape)}
        )

    # --- shape -----------------------------------------------------------
    @property
    def shape(self):
        return self.vars.shape[:-1]

    @property
    def ndim(self):
        return len(self.dims)

    @property
    def sizes(self):
        return dict(zip(self.dims, self.shape))

    @property
    def nterm(self):
        return self.vars.shape[-1]

    def _new(self, labels, coeffs, const, dims, coords):
        return LinExpr(self.model, labels, coeffs, const, dims, coords)

    # --- reductions and selections ----------------------------------------
    def sum(self, dim=None):
        """Sum over `dim` (a name or a list of names; all if None)."""
        if dim is None:
            dims = list(self.dims)
        else:
            dims = [dim] if isinstance(dim, str) else list(dim)
        axes = [self.dims.index(d) for d in dims]
        keep = [a for a in range(self.ndim) if a not in axes]
        order = keep + axes + [self.ndim]
        kept_shape = tuple(self.shape[a] for a in keep)
        labels = self.vars.transpose(order).reshape(kept_shape + (-1,))
        coeffs = self.coeffs.transpose(order).reshape(kept_shape + (-1,))
        const = self.const.sum(axis=tuple(axes)) if axes else self.const
        new_dims = tuple(self.dims[a] for a in keep)
        return self._new(
            labels,
            coeffs,
            np.asarray(const),
            new_dims,
            {d: self.coords[d] for d in new_dims if d in self.coords},
        )

    def isel(self, indexers=None, drop=False, **kwargs):
        full_dims = self.dims + ("_term",)
        labels, dims, coords = _isel(
            self.vars, full_dims, self.coords, indexers, kwargs
        )
        coeffs, _, _ = _isel(self.coeffs, full_dims, {}, indexers, kwargs)
        const, _, _ = _isel(self.const, self.dims, {}, indexers, kwargs)
        return self._new(labels, coeffs, const, dims[:-1], coords)

    def shift(self, **shifts):
        """Shift along dimensions by positions; the new places have no
        terms (and a constant of 0), as linopy's ``shift``."""
        labels, coeffs, const = self.vars, self.coeffs, self.const
        for d, k in shifts.items():
            axis = self.dims.index(d)
            labels = _shift(labels, k, axis, -1)
            coeffs = _shift(coeffs, k, axis, np.nan)
            const = _shift(const, k, axis, 0.0)
        return self._new(labels, coeffs, const, self.dims, self.coords)

    def where(self, cond, other=None):
        cond = _aligned(cond, self.dims, self.shape).astype(bool)
        labels = np.where(cond[..., None], self.vars, -1)
        coeffs = np.where(cond[..., None], self.coeffs, np.nan)
        const = np.where(cond, self.const, 0.0)
        return self._new(labels, coeffs, const, self.dims, self.coords)

    # --- arithmetic --------------------------------------------------------
    def _expand(self, dims, sizes):
        """Self over `dims` (a superset of its own), broadcast."""
        index = tuple(
            slice(None) if d in self.dims else np.newaxis for d in dims
        )
        order = [self.dims.index(d) for d in dims if d in self.dims]
        labels = self.vars.transpose(order + [self.ndim])[index + (Ellipsis,)]
        coeffs = self.coeffs.transpose(order + [self.ndim])[
            index + (Ellipsis,)
        ]
        const = self.const.transpose(order)[index] if order else self.const
        shape = tuple(sizes[d] for d in dims)
        return (
            np.broadcast_to(labels, shape + (self.nterm,)),
            np.broadcast_to(coeffs, shape + (self.nterm,)),
            np.broadcast_to(const, shape),
        )

    def __add__(self, other):
        if isinstance(other, Variable):
            other = other.to_linexpr()
        if isinstance(other, LinExpr):
            dims = self.dims + tuple(
                d for d in other.dims if d not in self.dims
            )
            sizes = {**other.sizes, **self.sizes}
            coords = {**other.coords, **self.coords}
            la, ca, ka = self._expand(dims, sizes)
            lb, cb, kb = other._expand(dims, sizes)
            return self._new(
                np.concatenate([la, lb], axis=-1),
                np.concatenate([ca, cb], axis=-1),
                ka + kb,
                dims,
                coords,
            )
        if isinstance(other, (AnonymousConstraint,)):
            return NotImplemented
        value = _aligned(other, self.dims, self.shape)
        return self._new(
            self.vars, self.coeffs, self.const + value, self.dims, self.coords
        )

    __radd__ = __add__

    def __neg__(self):
        return self._new(
            self.vars, -self.coeffs, -self.const, self.dims, self.coords
        )

    def __sub__(self, other):
        return self + (-other)

    def __rsub__(self, other):
        return (-self) + other

    def __mul__(self, other):
        if isinstance(other, (LinExpr, Variable)):
            raise TypeError("Only linear expressions are supported.")
        factor = np.asarray(
            _aligned(other, self.dims, self.shape), dtype=float
        )
        return self._new(
            self.vars,
            self.coeffs * factor[..., None],
            self.const * factor,
            self.dims,
            self.coords,
        )

    __rmul__ = __mul__

    def __truediv__(self, other):
        return self * (1.0 / np.asarray(other, dtype=float))

    def __le__(self, other):
        return AnonymousConstraint(self, "<=", other)

    def __ge__(self, other):
        return AnonymousConstraint(self, ">=", other)

    def __eq__(self, other):
        return AnonymousConstraint(self, "=", other)

    __hash__ = object.__hash__

    # --- values --------------------------------------------------------------
    @property
    def solution(self):
        values = self.model.values_of(self.vars)
        terms = np.where(self.vars >= 0, np.nan_to_num(self.coeffs), 0.0)
        result = (terms * np.nan_to_num(values)).sum(axis=-1) + self.const
        if self.ndim == 0:
            return float(result)
        return xr.DataArray(result, dims=self.dims, coords=dict(self.coords))

    @property
    def value(self):
        return self.solution

    def __repr__(self):
        return f"LinExpr {self.sizes} with {self.nterm} term(s) per row"


def _shift(array, k, axis, fill):
    out = np.full_like(array, fill, dtype=array.dtype)
    n = array.shape[axis]
    src = [slice(None)] * array.ndim
    dst = [slice(None)] * array.ndim
    if k >= 0:
        src[axis], dst[axis] = slice(0, max(n - k, 0)), slice(k, n)
    else:
        src[axis], dst[axis] = slice(-k, n), slice(0, max(n + k, 0))
    out[tuple(dst)] = array[tuple(src)]
    return out


class AnonymousConstraint:
    """``lhs <sign> rhs`` before it is added to the model."""

    def __init__(self, lhs, sign, rhs):
        self.lhs = lhs
        self.sign = sign
        self.rhs = rhs


class Constraint:
    """A constraint container: one row per element of its shape."""

    def __init__(self, model, name, lhs, sign, rhs, mask):
        self.model = model
        self.name = name
        self.dims = lhs.dims
        self.coords = lhs.coords
        self.shape = lhs.shape
        labels = lhs.vars.reshape(-1, lhs.nterm)
        coeffs = np.nan_to_num(lhs.coeffs.reshape(-1, lhs.nterm))
        rhs = np.asarray(rhs, dtype=float).ravel() - lhs.const.ravel()
        signs = sign.ravel()
        present = labels >= 0
        keep = present.any(axis=1) & ~np.isnan(rhs)
        if mask is not None:
            keep &= mask.ravel()
        # positions of the kept rows in the flat shape
        self.rows = np.flatnonzero(keep)
        labels, coeffs, present = labels[keep], coeffs[keep], present[keep]
        row = np.repeat(np.arange(len(self.rows)), labels.shape[1])
        present = present.ravel()
        self.row_index = row[present]
        self.col_index = labels.ravel()[present]
        self.data = coeffs.ravel()[present]
        self.rhs = rhs[keep]
        self.signs = signs[keep]
        self._dual = None

    @property
    def n_rows(self):
        return len(self.rows)

    def matrix(self, n_vars):
        """The rows as a sparse matrix (duplicate entries summed)."""
        return sp.csr_matrix(
            (self.data, (self.row_index, self.col_index)),
            shape=(self.n_rows, n_vars),
        )

    @property
    def dual(self):
        values = np.full(int(np.prod(self.shape)), np.nan)
        if self._dual is not None:
            values[self.rows] = self._dual
        return _Dual(values.reshape(self.shape))

    def __repr__(self):
        return f"Constraint {self.name!r} with {self.n_rows} row(s)"


class Objective:
    def __init__(self, model, expression, sense):
        self.model = model
        self.expression = expression
        self.sense = sense

    @property
    def value(self):
        return float(self.model.objective_value)


class LabelModel:
    """Stand-in for ``linopy.Model`` with the API the solph builders use.

    The label of a variable element is its column in the problem."""

    def __init__(self):
        self.n_vars = 0
        self.variables = {}
        self.constraints = {}
        self.objective = None
        self._lower = []
        self._upper = []
        self._kinds = {}
        self.solution = None
        self.objective_value = None
        self._constraint_count = 0

    # --- variables ------------------------------------------------------
    def add_variables(
        self,
        lower=-np.inf,
        upper=np.inf,
        coords=None,
        name=None,
        mask=None,
        binary=False,
        integer=False,
        **kwargs,
    ):
        if name is None:
            name = f"var{len(self.variables)}"
        if name in self.variables:
            raise ValueError(f"A variable {name!r} exists already.")
        coords = list(coords or [])
        dims = [
            getattr(c, "name", None) or f"dim_{k}"
            for k, c in enumerate(coords)
        ]
        shape = tuple(len(c) for c in coords)
        size = int(np.prod(shape)) if shape else 1
        labels = np.arange(self.n_vars, self.n_vars + size).reshape(shape)
        if binary:
            lower = 0.0 if lower is None or np.ndim(lower) == 0 else lower
            upper = 1.0 if upper is None or np.ndim(upper) == 0 else upper
        lower = np.asarray(_aligned(lower, dims, shape), dtype=float)
        upper = np.asarray(_aligned(upper, dims, shape), dtype=float)
        if binary:
            lower = np.maximum(lower, 0.0)
            upper = np.minimum(upper, 1.0)
        self._lower.append(lower.ravel())
        self._upper.append(upper.ravel())
        self.n_vars += size
        var = Variable(
            self,
            name,
            labels,
            dims,
            {d: np.asarray(c) for d, c in zip(dims, coords)},
        )
        self.variables[name] = var
        self._kinds[name] = (
            "binary" if binary else "integer" if integer else "continuous"
        )
        return var

    def relax(self, name):
        self._kinds[name] = "continuous"

    @property
    def binaries(self):
        return [n for n, k in self._kinds.items() if k == "binary"]

    @property
    def integers(self):
        return [n for n, k in self._kinds.items() if k == "integer"]

    def bounds(self):
        if not self._lower:
            return np.zeros(0), np.zeros(0)
        return np.concatenate(self._lower), np.concatenate(self._upper)

    def integer_columns(self):
        names = set(self.binaries) | set(self.integers)
        if not names:
            return np.zeros(0, dtype=np.int64)
        return np.sort(
            np.concatenate([self.variables[n]._labels.ravel() for n in names])
        )

    # --- expressions and constraints -----------------------------------
    def expression_from_terms(self, terms, dims, coords=None, const=None):
        """As :func:`oemof.solph._linopy._indexing.expression`."""
        shape = np.shape(terms[0][0])
        labels = np.stack(
            [np.asarray(lab, dtype=np.int64) for lab, _ in terms], axis=-1
        )
        coeffs = np.stack(
            [
                np.broadcast_to(np.asarray(c, dtype=float), shape)
                for _, c in terms
            ],
            axis=-1,
        )
        coeffs = np.where(labels >= 0, coeffs, np.nan)
        if const is None:
            const = np.zeros(shape)
        else:
            const = np.array(
                np.broadcast_to(np.asarray(const, dtype=float), shape)
            )
        return LinExpr(self, labels, coeffs, const, dims, coords)

    def add_constraints(
        self, lhs, sign=None, rhs=None, name=None, coords=None, mask=None
    ):
        if isinstance(lhs, AnonymousConstraint):
            lhs, sign, rhs = lhs.lhs, lhs.sign, lhs.rhs
        if isinstance(lhs, Variable):
            lhs = lhs.to_linexpr()
        if isinstance(rhs, (LinExpr, Variable)):
            lhs = lhs - rhs
            rhs = 0.0
        if rhs is None:
            rhs = 0.0
        if name is None:
            self._constraint_count += 1
            name = f"con{self._constraint_count}"
        if name in self.constraints:
            raise ValueError(f"A constraint {name!r} exists already.")
        if isinstance(sign, str):
            signs = np.full(lhs.shape, _sign(sign), dtype=object)
        else:
            signs = np.vectorize(_sign, otypes=[object])(
                _aligned(sign, lhs.dims, lhs.shape)
            )
        rhs = _aligned(rhs, lhs.dims, lhs.shape).astype(float)
        if mask is not None:
            mask = _aligned(mask, lhs.dims, lhs.shape).astype(bool)
        con = Constraint(self, name, lhs, signs, rhs, mask)
        self.constraints[name] = con
        return con

    @property
    def ncons(self):
        return sum(c.n_rows for c in self.constraints.values())

    @property
    def nvars(self):
        return self.n_vars

    def add_objective(self, expr, sense="min", overwrite=False):
        if self.objective is not None and not overwrite:
            raise ValueError("The model has an objective already.")
        if isinstance(expr, Variable):
            expr = expr.to_linexpr()
        if expr.ndim:
            expr = expr.sum()
        self.objective = Objective(self, expr, sense)

    def cost_vector(self):
        """Objective coefficients per column, and the constant."""
        c = np.zeros(self.n_vars)
        if self.objective is None:
            return c, 0.0
        expr = self.objective.expression
        present = expr.vars >= 0
        np.add.at(c, expr.vars[present], expr.coeffs[present])
        return c, float(np.sum(expr.const))

    # --- piecewise linear functions ---------------------------------------
    def add_piecewise_formulation(self, *pairs, method="incremental", name):
        """y = f(x) for a piecewise linear f given by breakpoints, as
        linopy's ``add_piecewise_formulation((y, ys), (x, xs))``. Every
        method is modelled with the incremental formulation (exact, needs
        no SOS support)."""
        points = [np.asarray(p, dtype=float) for _, p in pairs]
        variables = [v for v, _ in pairs]
        n_seg = len(points[0]) - 1
        steps = variables[0].shape
        dims = variables[0].dims
        coords = [pd.RangeIndex(n_seg, name=f"{name}_segment")] + [
            pd.Index(variables[0].coords.get(d, np.arange(n)), name=d)
            for d, n in zip(dims, steps)
        ]
        delta = self.add_variables(0.0, 1.0, coords, name=f"{name}_delta")
        seg_dims = (f"{name}_segment",) + dims
        for k, (var, pts) in enumerate(zip(variables, points)):
            # var - sum_s delta[s] * (pts[s + 1] - pts[s]) = pts[0]
            diff = np.diff(pts).reshape((-1,) + (1,) * len(steps))
            lhs = self.expression_from_terms(
                [(delta._labels, -diff)], seg_dims
            ).sum(seg_dims[0]) + self.expression_from_terms(
                [(var._labels, 1.0)], dims
            )
            self.add_constraints(lhs, "=", float(pts[0]), name=f"{name}_{k}")
        if n_seg > 1:
            zc = [pd.RangeIndex(n_seg - 1, name=f"{name}_order")] + coords[1:]
            z = self.add_variables(coords=zc, name=f"{name}_z", binary=True)
            order_dims = (f"{name}_order",) + dims
            # delta[s + 1] <= z[s] <= delta[s]
            self.add_constraints(
                self.expression_from_terms(
                    [(delta._labels[1:], 1.0), (z._labels, -1.0)], order_dims
                ),
                "<=",
                0.0,
                name=f"{name}_order_upper",
            )
            self.add_constraints(
                self.expression_from_terms(
                    [(z._labels, 1.0), (delta._labels[:-1], -1.0)], order_dims
                ),
                "<=",
                0.0,
                name=f"{name}_order_lower",
            )

    # --- solution ----------------------------------------------------------
    def values_of(self, labels):
        labels = np.asarray(labels)
        if self.solution is None:
            return np.full(labels.shape, np.nan)
        return np.where(
            labels >= 0, self.solution[np.maximum(labels, 0)], np.nan
        )

    def matrix(self):
        """All constraint rows as one matrix (container order)."""
        mats = [c.matrix(self.n_vars) for c in self.constraints.values()]
        if not mats:
            return sp.csr_matrix((0, self.n_vars))
        return sp.vstack(mats, format="csr")

    @property
    def matrices(self):
        """As linopy's ``Model.matrices``: A, c, row duals, labels."""
        duals = [
            c._dual if c._dual is not None else np.full(c.n_rows, np.nan)
            for c in self.constraints.values()
        ]
        return SimpleNamespace(
            A=self.matrix(),
            c=self.cost_vector()[0],
            dual=np.concatenate(duals) if duals else np.zeros(0),
            vlabels=np.arange(self.n_vars),
        )
