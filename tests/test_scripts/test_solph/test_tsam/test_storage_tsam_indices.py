# -*- coding: utf-8 -*-

# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

"""Time steps and losses used by a storage in TSAM mode.

Flows and `loss_rate` have one value for each time step (or segment) of the
typical periods. `min_storage_level` and `max_storage_level` have one value for
each time step (or segment) of all original periods.
"""

import numpy as np
import pandas as pd
import pyomo.environ as po
import pytest

from oemof import solph

pytestmark = pytest.mark.filterwarnings(
    "ignore::oemof.tools.debugging.ExperimentalFeatureWarning"
)

# For every capacity period: order of the typical periods and time steps (or
# segments) per typical period
ORDERS = [
    # one capacity period, repeated and reordered typical periods
    [([1, 0, 1], 3)],
    # the same number of typical time steps in both capacity periods
    [([0, 1, 0], 3), ([1, 0], 3)],
    # different numbers of typical time steps
    [([0], 3), ([0, 1], 3)],
    [([0, 1], 3), ([0], 3)],
    [([1, 0, 1], 3), ([0, 0], 2), ([1, 0], 4)],
]

# The duration of irregular time steps and segments differs between the
# capacity periods. If `varying` is set, it also varies within the typical
# periods.
TIME_STEPS = ["hourly", "irregular", "segments"]


class Case:
    """Input data of a model with one capacity period per entry of `orders`

    If `varying` is set, the loss rate and the duration of the time steps
    (unless they are hourly) vary within the typical periods.
    """

    def __init__(self, orders, time_steps, varying=False):
        self.orders = orders
        # Number of the typical time step for each original time step
        self.typical_step = []
        # One value for each typical time step
        self.loss_rate = []
        self.duration = []
        for p, (order, steps) in enumerate(orders):
            start = len(self.loss_rate)
            for k in sorted(set(order)):
                for g in range(steps):
                    loss_rate = 0.02 * (1 + p + 2 * k)
                    hours = 1 + p % 2
                    if varying:
                        loss_rate += 0.03 * g
                        # The sum is the same for every typical period.
                        hours += (g + k) % steps == 1
                    self.loss_rate.append(loss_rate)
                    self.duration.append(
                        1 if time_steps == "hourly" else hours
                    )
            for k in order:
                self.typical_step += [
                    start + k * steps + g for g in range(steps)
                ]
        self.segments = "segments" in time_steps
        self.reversed_segments = time_steps == "reversed segments"
        self.flow_capacity = 0.2
        # The last value is the limit at the end of the time horizon.
        steps = len(self.typical_step)
        self.min_level = [0.3 * (t % 4 == 1) for t in range(steps)] + [0]
        self.max_level = [0.9 - 0.02 * t for t in range(steps)] + [1]

    def build(self, invest, tsam=True, levels=None):
        steps = self.typical_step
        if tsam:
            steps = range(len(self.loss_rate))
        duration = [self.duration[t] for t in steps]

        tsa_parameters = None
        if tsam:
            tsa_parameters = []
            start = 0
            for order, width in self.orders:
                parameters = {"timesteps_per_period": width, "order": order}
                if self.segments:
                    parameters["timesteps_per_period"] = sum(
                        self.duration[start : start + width]
                    )
                    parameters["segments"] = {
                        (k, g): self.duration[start + k * width + g]
                        for k in range(len(set(order)))
                        for g in range(width)
                    }
                if self.reversed_segments:
                    parameters["segments"] = dict(
                        reversed(parameters["segments"].items())
                    )
                tsa_parameters.append(parameters)
                start += width * len(set(order))
        if tsam and self.segments:
            # The length of the steps is defined by the segments
            hours = np.arange(len(steps) + 1)
        else:
            hours = np.cumsum([0] + duration)
        timeindex = pd.Timestamp("2025-01-01") + pd.to_timedelta(hours, "h")

        investment_times = None
        if len(self.orders) > 1:
            lengths = [
                width * len(set(order) if tsam else order)
                for order, width in self.orders
            ]
            investment_times = timeindex[np.cumsum([0] + lengths)]

        es = solph.EnergySystem(
            timeindex=timeindex,
            infer_last_interval=False,
            investment_times=investment_times,
            tsa_parameters=tsa_parameters,
        )
        bus = solph.Bus(label="electricity")
        grid = solph.components.Source(
            label="grid",
            outputs={
                bus: solph.Flow(
                    variable_costs=[10 + 37 * t % 50 for t in steps]
                )
            },
        )
        load = solph.components.Sink(
            label="load",
            inputs={
                bus: solph.Flow(
                    nominal_capacity=1, fix=[0.1 * (t % 3) for t in steps]
                )
            },
        )
        capacity = 1
        if invest:
            capacity = solph.Investment(existing=1, maximum=1, ep_costs=1000)
        levels = levels or len(self.min_level)
        storage = solph.components.GenericStorage(
            label="storage",
            inputs={bus: solph.Flow(nominal_capacity=self.flow_capacity)},
            outputs={bus: solph.Flow(nominal_capacity=self.flow_capacity)},
            nominal_capacity=capacity,
            loss_rate=[self.loss_rate[t] for t in steps],
            balanced=False,
            min_storage_level=self.min_level[:levels],
            max_storage_level=self.max_level[:levels],
        )
        es.add(bus, grid, load, storage)
        model = solph.Model(es)
        if not tsam:
            # The storage is used equally whenever a typical period is used.
            model.equal_typical_periods = po.ConstraintList()
            for t, typical_step in enumerate(steps):
                first = steps.index(typical_step)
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


@pytest.mark.parametrize("invest", [True, False])
@pytest.mark.parametrize("varying", [True, False])
@pytest.mark.parametrize("time_steps", TIME_STEPS)
@pytest.mark.parametrize("orders", ORDERS)
def test_constraints_use_correct_time_steps(
    orders, time_steps, varying, invest
):
    """Compare limits and balances with a content calculated step by step"""
    case = Case(orders, time_steps, varying)
    model, block, storage = case.build(invest)
    bus = next(iter(storage.inputs))
    if invest:
        for p in model.CAPACITY_PERIODS:
            block.storage_capacity[storage, p].set_value(1)

    content = 0.5
    t = 0  # original time step
    cluster = 0
    for p, (order, steps) in enumerate(orders):
        for i, k in enumerate(order):
            block.inter_storage_content[storage, cluster].set_value(content)
            delta = 0
            for g in range(steps):
                block.intra_storage_delta[storage, p, k, g].set_value(delta)
                lower = block.storage_inter_minimum_level[storage, p, i, g]
                assert lower.slack() == pytest.approx(
                    content - case.min_level[t]
                )
                upper = block.storage_inter_maximum_level[storage, p, i, g]
                assert upper.slack() == pytest.approx(
                    case.max_level[t] - content
                )

                typical_step = case.typical_step[t]
                hours = case.duration[typical_step]
                retention = (1 - case.loss_rate[typical_step]) ** hours
                charged = 0.001 * (typical_step + 1)
                model.flow[bus, storage, typical_step].set_value(charged)
                model.flow[storage, bus, typical_step].set_value(0)
                delta = delta * retention + charged * hours
                content = content * retention + charged * hours
                t += 1
            block.intra_storage_delta[storage, p, k, steps].set_value(delta)
            cluster += 1
            block.inter_storage_content[storage, cluster].set_value(content)
            balance = block.inter_balance[storage, cluster - 1]
            assert balance.slack() == pytest.approx(0)

    assert t == len(case.typical_step)
    for balance in block.intra_balance.values():
        assert balance.slack() == pytest.approx(0)


@pytest.mark.parametrize("invest", [True, False])
@pytest.mark.parametrize("time_steps", TIME_STEPS + ["reversed segments"])
@pytest.mark.parametrize("orders", ORDERS)
def test_same_results_as_without_tsam(orders, time_steps, invest):
    case = Case(orders, time_steps, varying=True)
    model, _, storage = case.build(invest)
    model.solve(solver="cbc")
    reference, block, reference_storage = case.build(invest, tsam=False)
    reference.solve(solver="cbc")

    assert po.value(model.objective) == pytest.approx(
        po.value(reference.objective)
    )
    starts = np.arange(len(case.typical_step))
    if case.segments:
        # The results have one value per hour.
        duration = [case.duration[t] for t in case.typical_step]
        starts = np.cumsum([0] + duration[:-1])
    results = solph.processing.results(model)
    content = results[(storage, None)]["sequences"]["storage_content"]
    assert content.values[starts] == pytest.approx(
        [
            po.value(block.storage_content[reference_storage, t])
            for t in range(len(starts))
        ],
        abs=1e-6,
    )


@pytest.mark.parametrize("invest", [True, False])
@pytest.mark.parametrize("order", [[1, 0], [0, 1]])
@pytest.mark.parametrize(
    "loss_rate, duration, min_level, content",
    [
        # Loss rates of the first and the second original period, duration of
        # the two steps of each period, limit and content at the second step
        ([[0.2, 0.5], [0.2, 0.2]], [1, 1], 0.6, 0.64),
        ([[0.5, 0.2], [0.5, 0.5]], [1, 1], 0.6, 0.4),
        ([[0.36, 0.36], [0.2, 0.2]], [1, 2], 0.45, 0.512),
    ],
)
def test_limits_with_losses_of_previous_steps(
    loss_rate, duration, min_level, content, order, invest
):
    """The storage contains 0.8 MWh at the beginning and cannot be charged"""
    case = Case([(order, 2)], "hourly" if duration == [1, 1] else "segments")
    case.loss_rate = loss_rate[order[0]] + loss_rate[order[1]]
    case.duration = duration * 2
    case.flow_capacity = 0
    case.min_level = [0.8, min_level, 0, 0, 0]
    case.max_level = [0.8, 1, 1, 1, 1]
    model, _, storage = case.build(invest)
    if content < min_level:
        with pytest.raises(RuntimeError, match="infeasible"):
            model.solve(solver="cbc")
    else:
        model.solve(solver="cbc")
        results = solph.processing.results(model)
        values = results[(storage, None)]["sequences"]["storage_content"]
        assert values.iloc[:2].tolist() == pytest.approx([0.8, content])


@pytest.mark.parametrize("invest", [True, False])
def test_levels_for_all_original_time_steps(invest):
    """There are 12 typical and 15 original time steps"""
    case = Case([([0, 1, 0], 3), ([1, 0], 3)], "hourly")
    case.build(invest, levels=15)
    with pytest.raises(IndexError):
        case.build(invest, levels=14)
