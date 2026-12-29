# -*- coding: utf-8 -*-

"""A constraint to have one common limit for several components.

SPDX-FileCopyrightText: Patrik Schönfeldt

SPDX-License-Identifier: MIT

"""

from __future__ import annotations

from typing import TYPE_CHECKING

from oemof.network import Node
from pyomo import environ as po

if TYPE_CHECKING:
    from oemof.solph._models import Model


def shared_limit(
    model: Model | po.ConcreteModel,
    quantity: po.Var,
    limit_name: str,
    components: list[Node],
    weights: list[float],
    lower_limit: float = 0,
    upper_limit: float | None = None,
):
    r"""
    Adds a constraint to the given model that restricts
    the weighted sum of variables to a corridor.

    **The following constraints are build:**

      .. math::
        l_\mathrm{low} \le \sum v_i(t) \times w_i(t) \le l_\mathrm{up}
        \forall t

    Parameters
    ----------
    model : oemof.solph.Model or pyomo.environ.ConcreteModel
        Model to which the constraint is added.
    limit_name : str
        Name of the constraint to create
    quantity : pyomo.Var
        Shared Pyomo variable for all components of a type.
        (:math:`v_i(t)`)
        If it is defined for time points (e.g. the storage content),
        the limit is applied to all time points, including the last one.
        Otherwise, it is applied to all time steps.
    components : list of oemof.network.Nodes
        List of Nodes from `oemof.solph.components` of the same type
    weights : list of numeric values
        has to have the same length as the list of components
        (:math:`w_i(t)`)
    lower_limit : numeric, default=0
        the lower limit (:math:`l_\mathrm{low}`)
    upper_limit : numeric (optional)
        the upper limit (:math:`l_\mathrm{up}`)

    Examples
    --------
    The constraint can e.g. be used to define a common storage
    that is shared between parties but that do not exchange
    energy on balance sheet.
    Thus, every party has their own bus and storage, respectively,
    to model the energy flow. However, as the physical storage is shared,
    it has a common limit.

    >>> import pandas as pd
    >>> from oemof import solph
    >>> date_time_index = pd.date_range('1/1/2012', periods=6, freq='h')
    >>> energysystem = solph.EnergySystem(
    ...     timeindex=date_time_index,
    ...     infer_last_interval=False,
    ... )
    >>> b1 = solph.buses.Bus(label="Party1Bus")
    >>> b2 = solph.buses.Bus(label="Party2Bus")
    >>> storage1 = solph.components.GenericStorage(
    ...     label="Party1Storage",
    ...     nominal_capacity=5,
    ...     inputs={b1: solph.flows.Flow()},
    ...     outputs={b1: solph.flows.Flow()}
    ... )
    >>> storage2 = solph.components.GenericStorage(
    ...     label="Party2Storage",
    ...     nominal_capacity=5,
    ...     inputs={b1: solph.flows.Flow()},
    ...     outputs={b1: solph.flows.Flow()}
    ... )
    >>> energysystem.add(b1, b2, storage1, storage2)
    >>> components = [storage1, storage2]
    >>> model = solph.Model(energysystem)
    >>> solph.constraints.shared_limit(
    ...    model,
    ...    model.GenericStorageBlock.storage_content,
    ...    "limit_storage", components,
    ...    [1, 1], upper_limit=5
    ... )
    """

    # The last index of the quantity is the time. Storage contents are defined
    # for time points, so there is one more value than there are time steps.
    if tuple(quantity.index_set().subsets())[-1] is getattr(
        model, "TIMEPOINTS", None
    ):
        time_set = model.TIMEPOINTS
    else:
        time_set = model.TIMESTEPS

    setattr(model, limit_name, po.Var(time_set))

    for t in time_set:
        getattr(model, limit_name)[t].setlb(lower_limit)
        getattr(model, limit_name)[t].setub(upper_limit)

    weighted_sum_constraint = limit_name + "_constraint"

    def _weighted_sum_rule(m):
        for ts in time_set:
            lhs = sum(quantity[c, ts] * w for c, w in zip(components, weights))
            rhs = getattr(model, limit_name)[ts]
            expr = lhs == rhs
            getattr(m, weighted_sum_constraint).add(ts, expr)

    setattr(
        model,
        weighted_sum_constraint,
        po.Constraint(time_set, noruleinit=True),
    )
    setattr(
        model,
        weighted_sum_constraint + "_build",
        po.BuildAction(rule=_weighted_sum_rule),
    )
