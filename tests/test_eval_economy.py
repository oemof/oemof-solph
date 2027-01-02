# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

import pandas as pd
import pytest
from oemof.tools.debugging import ExperimentalFeatureWarning

from oemof import solph


def test_results_opex():

    date_time_index = solph.create_time_index(2025, number=4)

    # create the energysystem and assign the time index
    energysystem = solph.EnergySystem(
        timeindex=date_time_index, infer_last_interval=True
    )

    el_bus = solph.buses.Bus("el_bus")
    heat_bus = solph.buses.Bus("heat_bus")

    energysystem.add(el_bus, heat_bus)

    source = solph.components.Source(
        "source",
        outputs={
            el_bus: solph.flows.Flow(variable_costs=[10, 15, 20, 30, 15])
        },
    )

    demand = solph.components.Sink(
        "heat_demand",
        inputs={
            heat_bus: solph.flows.Flow(
                fix=[15, 42, 3, 9, 12],
                nominal_capacity=1,
            )
        },
    )

    hp = solph.components.Converter(
        "heat_pump",
        inputs={el_bus: solph.flows.Flow()},
        outputs={heat_bus: solph.flows.Flow()},
        conversion_factors={el_bus: 1 / 3},
    )

    energysystem.add(source, demand, hp)

    energysystem_model = solph.Model(energysystem)

    results = energysystem_model.solve(
        solver="cbc", solve_kwargs={"tee": True}
    )

    assert results.get("variable_costs").iloc[:, 2].tolist() == pytest.approx(
        [50, 210, 20, 90, 60]
    )


@pytest.mark.parametrize("variable_costs", [2, [1, 2, 3, 4]])
def test_results_variable_costs_half_hourly(variable_costs):
    flow_values = [1, 2, 3, 4]
    energysystem = solph.EnergySystem(
        timeindex=pd.date_range("2022-01-01", periods=5, freq="30min"),
        infer_last_interval=False,
    )
    bus = solph.buses.Bus("bus")
    source = solph.components.Source(
        "source",
        outputs={bus: solph.flows.Flow(variable_costs=variable_costs)},
    )
    demand = solph.components.Sink(
        "demand",
        inputs={bus: solph.flows.Flow(fix=flow_values, nominal_capacity=1)},
    )
    energysystem.add(bus, source, demand)

    model = solph.Model(energysystem)
    results = model.solve(solver="cbc")

    with pytest.warns(ExperimentalFeatureWarning):
        costs = results["variable_costs"]

    # The length of a time step is 0.5 h.
    expected = [
        flow * 0.5 * cost
        for flow, cost in zip(flow_values, solph.sequence(variable_costs, 4))
    ]
    assert costs[(source, bus)].tolist() == pytest.approx(expected)
    assert costs.index.equals(results["flow"].index)
    assert costs.sum().sum() == pytest.approx(model.objective())


def results_capex():

    date_time_index = solph.create_time_index(2025, number=4)

    # create the energysystem and assign the time index
    energysystem = solph.EnergySystem(
        timeindex=date_time_index, infer_last_interval=True
    )

    el_bus = solph.buses.Bus("el_bus")
    heat_bus = solph.buses.Bus("heat_bus")

    energysystem.add(el_bus, heat_bus)

    source = solph.components.Source(
        "source",
        outputs={el_bus: solph.flows.Flow()},
    )

    demand = solph.components.Sink(
        "heat_demand",
        inputs={
            heat_bus: solph.flows.Flow(
                fix=[15, 42, 3, 9, 12], nominal_capacity=1
            )
        },
    )

    hp = solph.components.Converter(
        "heat_pump",
        inputs={el_bus: solph.flows.Flow()},
        outputs={heat_bus: solph.flows.Flow(solph.Investment(ep_costs=100))},
        conversion_factors={el_bus: 1 / 3},
    )

    energysystem.add(source, demand, hp)

    energysystem_model = solph.Model(energysystem)

    results = energysystem_model.solve(
        solver="cbc", solve_kwargs={"tee": True}
    )

    assert results.get("investment_costs").iloc[0, 0] == 42 * 100


def test_results_storage():
    date_time_index = solph.create_time_index(2025, number=4)

    # create the energysystem and assign the time index
    energysystem = solph.EnergySystem(
        timeindex=date_time_index, infer_last_interval=True
    )

    bus = solph.buses.Bus("bus")
    energysystem.add(bus)

    source = solph.components.Source(
        "source",
        outputs={
            bus: solph.flows.Flow(fix=[20, 20, 10, 0, 0], nominal_capacity=1)
        },
    )

    demand = solph.components.Sink(
        "demand",
        inputs={bus: solph.flows.Flow(fix=10, nominal_capacity=1)},
    )

    storage = solph.components.GenericStorage(
        "storage",
        inputs={bus: solph.flows.Flow(solph.Investment(ep_costs=10))},
        outputs={bus: solph.flows.Flow()},
        nominal_capacity=solph.Investment(ep_costs=100),
    )
    energysystem.add(source, demand, storage)

    energysystem_model = solph.Model(energysystem)

    results = energysystem_model.solve(
        solver="cbc", solve_kwargs={"tee": True}
    )

    assert results.get("investment_costs").iloc[0, 0] == 100
    assert results.get("investment_costs").iloc[0, 1] == 2000
