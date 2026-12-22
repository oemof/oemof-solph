# -*- coding: utf-8 -*-

# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

"""Limits of the storage content at the end of the horizon in TSAM mode.

The first tests inspect the constraints of the model and do not need a solver.
The last ones compare the results with models without time series aggregation.
If a typical period is used more than once, the model without aggregation has
all time steps, and the storage flows are equal whenever the period is used.
"""

import pandas as pd
import pyomo.environ as po
import pytest

from oemof import solph

pytestmark = pytest.mark.filterwarnings(
    "ignore::oemof.tools.debugging.ExperimentalFeatureWarning"
)

HOURS = 3


def build_model(
    orders,
    invest,
    tsam=True,
    demand=None,
    price=None,
    existing=1,
    maximum=4,
    **storage_parameters,
):
    """Create a model with one capacity period per entry of `orders`

    `demand` and `price` have one value per time step of the typical periods.
    """
    # for every time step of the model, the step of the typical periods
    typical_steps = []
    lengths = []
    offset = 0
    for order in orders:
        periods = sorted(set(order)) if tsam else order
        typical_steps += [
            offset + HOURS * k + g for k in periods for g in range(HOURS)
        ]
        lengths.append(HOURS * len(periods))
        offset += HOURS * len(set(order))
    steps = len(typical_steps)
    demand = [demand[t] if demand else 0 for t in typical_steps]
    price = [price[t] if price else 1 for t in typical_steps]
    timeindex = pd.date_range("2025-01-01", periods=steps + 1, freq="h")

    investment_times = None
    if len(orders) > 1:
        starts = [sum(lengths[:p]) for p in range(len(orders) + 1)]
        investment_times = [timeindex[start] for start in starts]

    tsa_parameters = None
    if tsam:
        tsa_parameters = [
            {"timesteps_per_period": HOURS, "order": order} for order in orders
        ]

    es = solph.EnergySystem(
        timeindex=timeindex,
        infer_last_interval=False,
        investment_times=investment_times,
        tsa_parameters=tsa_parameters,
    )
    bus = solph.Bus(label="electricity")
    grid = solph.components.Source(
        label="grid",
        outputs={bus: solph.Flow(variable_costs=price)},
    )
    load = solph.components.Sink(
        label="load",
        inputs={bus: solph.Flow(nominal_capacity=1, fix=demand)},
    )
    if invest:
        capacity = solph.Investment(
            existing=existing, maximum=maximum, ep_costs=1
        )
    else:
        capacity = existing
    storage = solph.components.GenericStorage(
        label="storage",
        inputs={bus: solph.Flow(nominal_capacity=5)},
        outputs={bus: solph.Flow(nominal_capacity=5)},
        nominal_capacity=capacity,
        **storage_parameters,
    )
    es.add(bus, grid, load, storage)
    model = solph.Model(es)
    if not tsam:
        model.equal_typical_periods = po.ConstraintList()
        for t, typical_step in enumerate(typical_steps):
            first = typical_steps.index(typical_step)
            if first < t:
                for flow in [(bus, storage), (storage, bus)]:
                    model.equal_typical_periods.add(
                        model.flow[flow, t] == model.flow[flow, first]
                    )
    if invest:
        block = model.GenericInvestmentStorageBlock
    else:
        block = model.GenericStorageBlock
    return model, block, storage


@pytest.mark.parametrize(
    "orders, balanced",
    [
        # one typical period used twice
        ([[0, 0]], False),
        # several typical periods
        ([[0, 1, 1, 0]], False),
        # two capacity periods, the last capacity can be the smaller one
        ([[0, 1, 0], [1, 0]], False),
        ([[0, 1, 0], [1, 0]], True),
    ],
)
@pytest.mark.parametrize("invest", [True, False])
def test_final_content_is_limited(orders, balanced, invest):
    model, block, storage = build_model(
        orders,
        invest,
        existing=2,
        balanced=balanced,
        min_storage_level=0.25,
        max_storage_level=0.75,
    )
    if invest:
        # only the capacity of the last period counts
        for p in model.CAPACITY_PERIODS:
            block.storage_capacity[storage, p].set_value(100)
        block.storage_capacity[storage, p].set_value(2)
    last = sum(len(order) for order in orders)
    content = block.inter_storage_content[storage, last]
    minimum = block.storage_final_minimum_level[storage]
    maximum = block.storage_final_maximum_level[storage]

    for value, above_minimum, below_maximum in [
        (0.4, False, True),
        (0.5, True, True),
        (1.5, True, True),
        (1.6, True, False),
    ]:
        content.set_value(value)
        assert po.value(minimum.expr) == above_minimum
        assert po.value(maximum.expr) == below_maximum


# The two typical periods of three hours are used four times.
SCALAR = 0.5
WITH_END = [0.5] * 12 + [0.6]
WITHOUT_END = [0.5] * 12


@pytest.mark.parametrize("invest", [True, False])
@pytest.mark.parametrize("minimum", [SCALAR, WITH_END, WITHOUT_END])
@pytest.mark.parametrize("maximum", [SCALAR, WITH_END, WITHOUT_END])
def test_final_level_of_scalars_and_time_series(invest, minimum, maximum):
    """Each level is applied if it has a value for the final content"""
    _, block, storage = build_model(
        [[0, 1, 1, 0]],
        invest,
        balanced=False,
        min_storage_level=minimum,
        max_storage_level=maximum,
    )
    if invest:
        block.storage_capacity[storage, 0].set_value(1)
    content = block.inter_storage_content[storage, 4]

    for level, constraint, step in [
        (minimum, block.storage_final_minimum_level, -0.01),
        (maximum, block.storage_final_maximum_level, 0.01),
    ]:
        if level is WITHOUT_END:
            assert storage not in constraint
        else:
            limit = 0.6 if level is WITH_END else 0.5
            content.set_value(limit)
            assert po.value(constraint[storage].expr)
            content.set_value(limit + step)
            assert not po.value(constraint[storage].expr)


@pytest.mark.parametrize(
    "orders, length, is_applied",
    [
        # one capacity period, 12 time steps
        ([[0, 1, 1, 0]], 12, False),
        ([[0, 1, 1, 0]], 13, True),
        ([[0, 1, 1, 0]], 14, False),
        # 15 time steps, but the index of the model ends at 12
        ([[0, 1, 0], [1, 0]], 12, False),
        ([[0, 1, 0], [1, 0]], 13, False),
        ([[0, 1, 0], [1, 0]], 15, False),
        ([[0, 1, 0], [1, 0]], 16, True),
        ([[0, 1, 0], [1, 0]], 17, False),
        # 21 time steps, but the index of the model ends at 15
        ([[0, 1, 0, 1], [0, 1, 0]], 16, False),
        ([[0, 1, 0, 1], [0, 1, 0]], 21, False),
        ([[0, 1, 0, 1], [0, 1, 0]], 22, True),
        # 12 time steps, the first capacity period needs the highest index
        ([[0, 0, 0], [0]], 12, False),
        ([[0, 0, 0], [0]], 13, True),
    ],
)
@pytest.mark.parametrize("invest", [True, False])
def test_length_of_time_series(orders, length, is_applied, invest):
    """Exactly one value more than there are expanded steps is needed"""
    _, block, storage = build_model(
        orders,
        invest,
        balanced=False,
        min_storage_level=[0.25] * (length - 1) + [0.4],
        max_storage_level=[0.75] * (length - 1) + [0.6],
    )
    minimum = block.storage_final_minimum_level
    maximum = block.storage_final_maximum_level
    assert (storage in minimum) == is_applied
    assert (storage in maximum) == is_applied

    if is_applied:
        if invest:
            for p in range(len(orders)):
                block.storage_capacity[storage, p].set_value(1)
        last = sum(len(order) for order in orders)
        content = block.inter_storage_content[storage, last]
        for value, above_minimum, below_maximum in [
            (0.39, False, True),
            (0.4, True, True),
            (0.6, True, True),
            (0.61, True, False),
        ]:
            content.set_value(value)
            assert po.value(minimum[storage].expr) == above_minimum
            assert po.value(maximum[storage].expr) == below_maximum


@pytest.mark.parametrize("invest", [True, False])
def test_balanced_storage_with_different_final_level(invest):
    """The constraint is only left out if the initial limit is the same"""
    _, block, storage = build_model(
        [[0, 1, 1, 0]],
        invest,
        balanced=True,
        min_storage_level=SCALAR,
        max_storage_level=WITH_END,
    )
    assert storage not in block.storage_final_minimum_level
    assert storage in block.storage_final_maximum_level


@pytest.mark.parametrize(
    "orders",
    [
        # every typical period represents only itself
        [[0, 1]],
        [[0, 1], [0, 1]],
        # repeated typical periods
        [[0, 1, 1, 2]],
        [[0, 1, 0], [1, 0]],
        [[0, 1, 0, 1], [0, 0, 1]],
        [[0, 0, 0], [0]],
    ],
)
@pytest.mark.parametrize("invest", [True, False])
@pytest.mark.parametrize("last_price", [-50, 200])
@pytest.mark.parametrize("minimum", ["scalar", "time series"])
@pytest.mark.parametrize("maximum", ["scalar", "time series"])
def test_optimum_is_the_same_without_aggregation(
    orders, invest, last_price, minimum, maximum
):
    """Charging or discharging in the last time step is attractive"""
    typical_steps = sum(HOURS * len(set(order)) for order in orders)
    steps = sum(HOURS * len(order) for order in orders)
    # typical step that represents the last time step
    unused_periods = len(set(orders[-1])) - 1 - orders[-1][-1]
    last_step = typical_steps - 1 - HOURS * unused_periods
    demand = [0.1] * typical_steps
    demand[last_step] = 0.9
    price = [100] * typical_steps
    price[last_step] = last_price

    levels = {
        "min_storage_level": 0.25,
        "max_storage_level": 0.75,
    }
    if minimum == "time series":
        levels["min_storage_level"] = [0.25] * steps + [0.4]
    if maximum == "time series":
        levels["max_storage_level"] = [0.75] * steps + [0.6]

    objective = {}
    final_content = {}
    for tsam in [True, False]:
        model, block, storage = build_model(
            orders,
            invest,
            tsam=tsam,
            demand=demand,
            price=price,
            maximum=0,
            balanced=False,
            loss_rate=0.02,
            **levels,
        )
        model.solve(solver="cbc")
        objective[tsam] = po.value(model.objective)
        if tsam:
            content = block.inter_storage_content[storage, steps // HOURS]
        else:
            content = block.storage_content[storage, steps]
        final_content[tsam] = po.value(content)

    assert objective[True] == pytest.approx(objective[False])
    assert final_content[True] == pytest.approx(final_content[False])
