# -*- coding: utf-8 -*-

# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

"""Initial and final content of an investment storage in TSAM mode.

Most of these tests inspect the constraints of the model and do not need a
solver. The last ones compare models in which every typical period represents
only itself with the same models without time series aggregation.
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
    tsam=True,
    demand=None,
    price=None,
    existing=1,
    maximum=4,
    ep_costs=1,
    **storage_parameters,
):
    """Create a model with one capacity period per entry of `orders`"""
    lengths = [HOURS * len(set(order)) for order in orders]
    steps = sum(lengths)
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
        outputs={bus: solph.Flow(variable_costs=price or [1] * steps)},
    )
    load = solph.components.Sink(
        label="load",
        inputs={
            bus: solph.Flow(nominal_capacity=1, fix=demand or [0] * steps)
        },
    )
    storage = solph.components.GenericStorage(
        label="storage",
        inputs={bus: solph.Flow(nominal_capacity=2)},
        outputs={bus: solph.Flow(nominal_capacity=2)},
        nominal_capacity=solph.Investment(
            existing=existing, maximum=maximum, ep_costs=ep_costs
        ),
        **storage_parameters,
    )
    es.add(bus, grid, load, storage)
    model = solph.Model(es)
    return model, model.GenericInvestmentStorageBlock, storage


# one typical period used twice, several typical periods, two capacity periods
ORDERS = [[[0, 0]], [[0, 1, 1, 0]], [[0, 1, 0], [1, 0]]]


@pytest.mark.parametrize("orders", ORDERS)
@pytest.mark.parametrize("balanced", [True, False])
@pytest.mark.parametrize("initial_storage_level", [0, 0.5, 1])
def test_initial_content_is_fraction_of_total_capacity(
    orders, balanced, initial_storage_level
):
    _, block, storage = build_model(
        orders, initial_storage_level=initial_storage_level, balanced=balanced
    )
    block.invest[storage, 0].set_value(3)
    content = block.inter_storage_content[storage, 0]
    constraint = block.init_content_fix[storage]

    content.set_value(4 * initial_storage_level)
    assert po.value(constraint.expr)

    content.set_value(4 * initial_storage_level + 0.1)
    assert not po.value(constraint.expr)


@pytest.mark.parametrize("orders", ORDERS)
def test_free_initial_content_is_limited_by_total_capacity(orders):
    _, block, storage = build_model(orders, balanced=False)
    block.invest[storage, 0].set_value(3)
    content = block.inter_storage_content[storage, 0]
    constraint = block.init_content_limit[storage]

    content.set_value(4)
    assert po.value(constraint.expr)

    content.set_value(4.1)
    assert not po.value(constraint.expr)


@pytest.mark.parametrize("orders", ORDERS)
@pytest.mark.parametrize("initial_storage_level", [None, 0.5])
def test_balanced_couples_first_and_last_content(
    orders, initial_storage_level
):
    model, block, storage = build_model(
        orders, initial_storage_level=initial_storage_level, balanced=True
    )
    last = sum(len(order) for order in orders)
    assert model.CLUSTERS_OFFSET.at(-1) == last

    # contents in between must not matter
    for i in range(last):
        block.inter_storage_content[storage, i].set_value(2 + i)
    constraint = block.balanced_cstr[storage]

    block.inter_storage_content[storage, last].set_value(2)
    assert po.value(constraint.expr)

    block.inter_storage_content[storage, last].set_value(0)
    assert not po.value(constraint.expr)


def test_unbalanced_storage_is_not_coupled():
    _, block, storage = build_model([[0, 1, 1, 0]], balanced=False)
    assert storage not in block.balanced_cstr


@pytest.mark.parametrize("orders", [[[0, 1]], [[0, 1], [0, 1]]])
@pytest.mark.parametrize("existing", [0, 0.25])
@pytest.mark.parametrize("loss_rate", [0, 0.02])
@pytest.mark.parametrize("balanced", [True, False])
@pytest.mark.parametrize("initial_storage_level", [None, 0.5])
def test_identity_aggregation_gives_original_optimum(
    orders, existing, loss_rate, balanced, initial_storage_level
):
    steps = sum(HOURS * len(order) for order in orders)
    objective = {}
    invest = {}
    for tsam in [True, False]:
        model, block, storage = build_model(
            orders,
            tsam=tsam,
            demand=([0.45, 0.2, 0.45, 0.1, 0.6, 0.3] * 2)[:steps],
            price=([180, 40, 180, 150, 30, 200] * 2)[:steps],
            existing=existing,
            maximum=1,
            ep_costs=20,
            loss_rate=loss_rate,
            balanced=balanced,
            initial_storage_level=initial_storage_level,
            inflow_conversion_factor=0.9,
            outflow_conversion_factor=0.9,
        )
        model.solve(solver="cbc")
        objective[tsam] = po.value(model.objective)
        invest[tsam] = [
            po.value(block.invest[storage, p]) for p in model.CAPACITY_PERIODS
        ]

    assert objective[True] == pytest.approx(objective[False])
    assert invest[True] == pytest.approx(invest[False], abs=1e-6)
