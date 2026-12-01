# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

import pandas as pd
import pytest

from oemof import solph


def _build_energy_system():
    date_time_index = pd.date_range("1/1/2020", periods=5, freq="h")
    return solph.EnergySystem(
        timeindex=date_time_index,
        infer_last_interval=True,
    )


def test_investment_limit_includes_invest_nonconvex_flow():
    es = _build_energy_system()
    bus = solph.buses.Bus(label="bus", balanced=False)
    src = solph.components.Source(
        label="src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(maximum=10, ep_costs=10),
                minimum=0.5,
                nonconvex=solph.NonConvex(),
                variable_costs=-10,
            )
        },
    )
    es.add(bus, src)

    model = solph.Model(es)
    solph.constraints.investment_limit(model, limit=50)
    model.solve(solver="highs")

    assert model.InvestNonConvexFlowBlock.invest[src, bus, 0].value == (
        pytest.approx(5.0)
    )
    assert model.InvestNonConvexFlowBlock.investment_costs() == (
        pytest.approx(50.0)
    )


def test_investment_limit_combined_convex_and_nonconvex():
    es = _build_energy_system()
    bus = solph.buses.Bus(label="bus", balanced=False)
    convex_src = solph.components.Source(
        label="convex_src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(maximum=4, ep_costs=10),
                variable_costs=-20,
            )
        },
    )
    nonconvex_src = solph.components.Source(
        label="nonconvex_src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(maximum=10, ep_costs=10),
                minimum=0.5,
                nonconvex=solph.NonConvex(),
                variable_costs=-10,
            )
        },
    )
    es.add(bus, convex_src, nonconvex_src)

    model = solph.Model(es)
    solph.constraints.investment_limit(model, limit=60)
    model.solve(solver="highs")

    total_cost = (
        model.InvestmentFlowBlock.investment_costs()
        + model.InvestNonConvexFlowBlock.investment_costs()
    )
    assert total_cost == pytest.approx(60.0)
    assert model.InvestmentFlowBlock.invest[convex_src, bus, 0].value == (
        pytest.approx(4.0)
    )
    assert model.InvestNonConvexFlowBlock.invest[
        nonconvex_src, bus, 0
    ].value == pytest.approx(2.0)


def test_additional_investment_flow_limit_nonconvex_and_default_properties():
    es = _build_energy_system()
    bus = solph.buses.Bus(label="bus", balanced=False)
    convex_src = solph.components.Source(
        label="convex_src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(
                    maximum=5,
                    ep_costs=1,
                    custom_properties={"space": 2},
                ),
                variable_costs=-20,
            )
        },
    )
    untagged_src = solph.components.Source(
        label="untagged_src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(maximum=5, ep_costs=1),
                variable_costs=-1,
            )
        },
    )
    nonconvex_src = solph.components.Source(
        label="nonconvex_src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(
                    maximum=10,
                    ep_costs=1,
                    custom_properties={"space": 3},
                ),
                minimum=0.5,
                nonconvex=solph.NonConvex(),
                variable_costs=-10,
            )
        },
    )
    es.add(bus, convex_src, untagged_src, nonconvex_src)

    model = solph.Model(es)
    solph.constraints.additional_investment_flow_limit(
        model, "space", limit=22
    )
    model.solve(solver="highs")

    assert model.invest_limit_space() == pytest.approx(22.0)
    assert model.InvestmentFlowBlock.invest[convex_src, bus, 0].value == (
        pytest.approx(5.0)
    )
    assert model.InvestNonConvexFlowBlock.invest[
        nonconvex_src, bus, 0
    ].value == pytest.approx(4.0)


def test_additional_investment_flow_limit_nonconvex_only():
    es = _build_energy_system()
    bus = solph.buses.Bus(label="bus", balanced=False)
    src = solph.components.Source(
        label="src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(
                    maximum=10,
                    ep_costs=1,
                    custom_properties={"space": 2},
                ),
                minimum=0.5,
                nonconvex=solph.NonConvex(),
                variable_costs=-10,
            )
        },
    )
    es.add(bus, src)

    model = solph.Model(es)
    solph.constraints.additional_investment_flow_limit(
        model, "space", limit=12
    )
    model.solve(solver="highs")

    assert model.invest_limit_space() == pytest.approx(12.0)
    assert model.InvestNonConvexFlowBlock.invest[src, bus, 0].value == (
        pytest.approx(6.0)
    )
