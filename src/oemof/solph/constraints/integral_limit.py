# -*- coding: utf-8 -*-

"""Constraints to limit total values that are dependent on several Flows.

SPDX-FileCopyrightText: Uwe Krien <krien@uni-bremen.de>
SPDX-FileCopyrightText: Simon Hilpert
SPDX-FileCopyrightText: Patrik Schönfeldt
SPDX-FileCopyrightText: Johannes Röder
SPDX-FileCopyrightText: Johannes Kochems
SPDX-FileCopyrightText: Johannes Giehl

SPDX-License-Identifier: MIT

"""

from __future__ import annotations

import warnings
from typing import TYPE_CHECKING

from oemof.network import Node
from pyomo import environ as po

from oemof.solph._plumbing import sequence

if TYPE_CHECKING:
    from oemof.solph._models import Model
    from oemof.solph.flows._flow import Flow


def emission_limit(
    om: Model | po.ConcreteModel,
    flows: dict[tuple[Node, Node], Flow] | None = None,
    limit: float | None = None,
):
    r"""
    Short handle for generic_integral_limit() with keyword="emission_factor".
    Can be used to impose an emissions budget limit in a multi-period model.

    The total emissions can be retrieved after optimization by calling
    ``om.integral_limit_emission_factor()``, see
    :func:`generic_integral_limit`.

    Note
    ----
    Flow objects require an attribute "emission_factor"!

    """
    generic_integral_limit(
        om, keyword="emission_factor", flows=flows, upper_limit=limit
    )


def generic_integral_limit(
    om: Model | po.ConcreteModel,
    keyword: str,
    flows: dict[tuple[Node, Node], Flow] | None = None,
    upper_limit: float | None = None,
    lower_limit: float | None = None,
    limit: float | None = None,
    limit_name: str | None = None,
) -> Model | po.ConcreteModel:
    r"""Set a global limit for flows weighted by attribute named keyword.
    The attribute named keyword has to be added
    to every flow you want to take into account.

    The total value of the keyword attributes is stored in the model as a
    Pyomo expression named `limit_name` (``integral_limit_{keyword}`` by
    default). After optimization, its value can be retrieved by calling
    the expression, e.g. ``om.integral_limit_my_factor()``, or with
    ``pyomo.environ.value(om.integral_limit_my_factor)``.

    Parameters
    ----------
    om : oemof.solph.Model or pyomo.environ.ConcreteModel
        Model to which constraints are added.
    flows : dict (optional)
        Dictionary holding the flows that should be considered in constraint.
        Keys are (source, target) objects of the Flow. If no dictionary is
        given all flows containing the keyword attribute will be
        used.
    keyword : string
        attribute to consider
    limit_name : string
        Unique name for the constraint,
        Defaults to "integral_limit_{keyword}".
    upper_limit : numeric
        Absolute upper limit of keyword attribute for the energy system.
    lower_limit : numeric
        Absolute lower limit of keyword attribute for the energy system.

    Note
    ----
    Flow objects require an attribute named like keyword!


    **Constraint:**

    .. math:: \sum_{i \in F_E} \sum_{t \in T} P_i(p, t) \cdot w_i(t)
               \cdot \tau(t) \leq UB

    .. math:: \sum_{i \in F_E} \sum_{t \in T} P_i(p, t) \cdot w_i(t)
               \cdot \tau(t) \geq LB


    With `F_I` being the set of flows considered for the integral limit and
    `T` being the set of time steps. In TSAM mode, every time step of a
    typical period is additionally weighted by the number of occurrences
    of that typical period, so that the limit applies to the full time
    horizon.

    The symbols used are defined as follows
    (with Variables (V) and Parameters (P)):

    ================= ==== ====================================================
    math. symbol      type explanation
    ================= ==== ====================================================
    :math:`P_n(p, t)` V    power flow :math:`n` at time index :math:`p, t`
    :math:`w_N(t)`    P    weight given to Flow named according to `keyword`
    :math:`\tau(t)`   P    width of time step :math:`t`
    :math:`UB`        P    global limit given by keyword `upper_limit`
    :math:`LB`        P    global limit given by keyword `lower_limit`
    ================= ==== ====================================================

    Examples
    --------
    >>> import pandas as pd
    >>> from oemof import solph
    >>> date_time_index = pd.date_range('1/1/2012', periods=6, freq='h')
    >>> energysystem = solph.EnergySystem(
    ...     timeindex=date_time_index,
    ...     infer_last_interval=False,
    ... )
    >>> bel = solph.buses.Bus(label='electricityBus')
    >>> flow1 = solph.flows.Flow(
    ...     nominal_capacity=100,
    ...     custom_properties={"my_factor": 0.8},
    ... )
    >>> flow2 = solph.flows.Flow(nominal_capacity=50)
    >>> src1 = solph.components.Source(label='source1', outputs={bel: flow1})
    >>> src2 = solph.components.Source(label='source2', outputs={bel: flow2})
    >>> energysystem.add(bel, src1, src2)
    >>> model = solph.Model(energysystem)
    >>> flow_with_keyword = {(src1, bel): flow1, }
    >>> model = solph.constraints.generic_integral_limit(
    ...     model, "my_factor", flow_with_keyword, upper_limit=777)
    """
    flows = _check_and_set_flows(om, flows, keyword)
    if limit_name is None:
        limit_name = "integral_limit_" + keyword

    if limit is not None:
        msg = (
            "The keyword argument 'limit' to generic_integral_limit has been"
            "renamed to 'upper_limit'. The transitional wrapper will be"
            "deleted in a future version."
        )
        warnings.warn(msg, FutureWarning)
        upper_limit = limit

    if upper_limit is None and lower_limit is None:
        raise ValueError(
            "At least one of upper_limit and lower_limit needs to be defined."
        )

    setattr(
        om,
        limit_name,
        po.Expression(
            expr=sum(
                om.flow[i, o, t]
                * om.timeincrement[t]
                * om.tsam_weighting[t]
                * sequence(flows[i, o].custom_properties[keyword])[t]
                for (i, o) in flows
                for t in om.TIMESTEPS
            )
        ),
    )

    if upper_limit is not None:
        setattr(
            om,
            limit_name + "_upper_limit",
            po.Constraint(expr=(getattr(om, limit_name) <= upper_limit)),
        )
    if lower_limit is not None:
        setattr(
            om,
            limit_name + "_lower_limit",
            po.Constraint(expr=(getattr(om, limit_name) >= lower_limit)),
        )

    return om


def _check_and_set_flows(
    om: Model | po.ConcreteModel,
    flows: dict[tuple[Node, Node], Flow] | None,
    keyword: str,
) -> dict[tuple[Node, Node], Flow]:
    """Checks and sets flows if needed

    Parameters
    ----------
    om : oemof.solph.Model or pyomo.environ.ConcreteModel
        Model to which constraints are added.
    flows : dict
        Dictionary holding the flows that should be considered in constraint.
        Keys are (source, target) objects of the Flow. If no dictionary is
        given all flows containing the keyword attribute will be
        used.
    keyword : string
        attribute to consider

    Returns
    -------
    flows : dict
        the flows to be considered
    """
    if flows is None:
        flows = {}
        for i, o in om.flows:
            if keyword in om.flows[i, o].custom_properties:
                flows[(i, o)] = om.flows[i, o]

    else:
        for i, o in flows:
            if keyword not in flows[i, o].custom_properties:
                raise AttributeError(
                    (
                        "Flow with source: {0} and target: {1} "
                        "has no attribute {2}."
                    ).format(i.label, o.label, keyword)
                )

    return flows
