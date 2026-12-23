# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

# -*- coding: utf-8 -*-

import numpy as np
import pandas as pd
import pytest
from oemof.tools.debugging import ExperimentalFeatureWarning

from oemof import solph


def test_relative_losses():
    cases = [
        {"number": 500, "interval": 2},
        {"number": 1000, "interval": 1},
        {"number": 2000, "interval": 0.5},
    ]

    for case in cases:
        es = solph.EnergySystem(
            timeindex=solph.create_time_index(
                year=2023, number=case["number"], interval=case["interval"]
            ),
            infer_last_interval=True,
        )

        bus = solph.Bus("slack_bus", balanced=False)
        es.add(bus)

        storage = solph.components.GenericStorage(
            "storage",
            inputs={bus: solph.Flow(variable_costs=1)},
            outputs={bus: solph.Flow(variable_costs=1)},
            nominal_capacity=10,
            initial_storage_level=1,
            loss_rate=0.004125876075,  # half life of one week
        )
        es.add(storage)

        model = solph.Model(es)
        results = model.solve()

        case["result"] = np.array(results["storage_content"][storage])

    for i in range(500):
        assert (
            cases[0]["result"][i]
            == pytest.approx(cases[1]["result"][2 * i])
            == pytest.approx(cases[2]["result"][4 * i])
        )


def test_invest_power_uncoupled():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(
            year=2023,
            number=10,
        ),
        infer_last_interval=False,
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        "storage",
        inputs={
            bus: solph.Flow(
                variable_costs=-1,
                nominal_capacity=solph.Investment(ep_costs=0.1),
            )
        },
        outputs={
            bus: solph.Flow(
                variable_costs=1,
                nominal_capacity=solph.Investment(ep_costs=0.1),
            )
        },
        nominal_capacity=10,
        initial_storage_level=0,
        balanced=False,
    )
    es.add(storage)

    model = solph.Model(es)
    results = model.solve()

    assert np.allclose(
        results["storage_content"][storage], np.arange(0, 10.5, 1)
    )

    capacity_inflow = results["nominal_capacity"][(bus, storage)]
    assert capacity_inflow[0] == pytest.approx(1)

    capacity_outflow = results["nominal_capacity"][(storage, bus)]
    assert capacity_outflow[0] == pytest.approx(0)


def test_invest_power_coupled():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(
            year=2023,
            number=10,
        ),
        infer_last_interval=False,
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        "storage",
        inputs={
            bus: solph.Flow(
                variable_costs=-1,
                nominal_capacity=solph.Investment(ep_costs=0.1),
            )
        },
        outputs={
            bus: solph.Flow(
                variable_costs=1,
                nominal_capacity=solph.Investment(ep_costs=0.1),
            )
        },
        nominal_capacity=10,
        invest_relation_input_output=0.5,
        initial_storage_level=0,
        balanced=False,
    )
    es.add(storage)

    model = solph.Model(es)
    results = model.solve()

    storage_content = results["storage_content"][storage]
    assert np.allclose(storage_content, np.arange(0, 10.5, 1))

    capacity_inflow = results["nominal_capacity"][(bus, storage)]
    assert capacity_inflow[0] == pytest.approx(1)

    capacity_outflow = results["nominal_capacity"][(storage, bus)]
    assert capacity_outflow[0] == pytest.approx(2)


def test_storage_charging():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(
            year=2023,
            number=10,
        ),
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        "storage",
        inputs={bus: solph.Flow(nominal_capacity=2, variable_costs=-2)},
        outputs={bus: solph.Flow(nominal_capacity=0.1)},
        nominal_capacity=19,
        initial_storage_level=0,
        balanced=False,
    )
    es.add(storage)

    model = solph.Model(es)
    results = model.solve()

    assert list(results["flow"][(bus, storage)]) == 10 * [2]

    storage_content = list(results["storage_content"][storage])
    assert storage_content == pytest.approx([i * 1.9 for i in range(0, 11)])


def test_invest_content_uncoupled():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(
            year=2023,
            number=10,
        ),
        infer_last_interval=False,
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        "storage",
        inputs={bus: solph.Flow(nominal_capacity=2, variable_costs=-2)},
        outputs={bus: solph.Flow(nominal_capacity=0.1)},
        nominal_capacity=solph.Investment(
            ep_costs=0.1,
        ),
        initial_storage_level=0,
        balanced=False,
    )
    es.add(storage)

    model = solph.Model(es)
    results = model.solve()

    storage_inflow = results["flow"][(bus, storage)]
    assert list(storage_inflow) == 10 * [2]

    storage_content = list(results["storage_content"][storage])
    assert storage_content == pytest.approx([i * 1.9 for i in range(0, 11)])

    invest_capacity = results["storage_capacity"][storage]
    assert invest_capacity[0] == pytest.approx(19)


def test_invest_content_minimum():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(
            year=2023,
            number=10,
        ),
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        "storage",
        inputs={bus: solph.Flow(nominal_capacity=2, variable_costs=-2)},
        outputs={bus: solph.Flow(nominal_capacity=0.1, variable_costs=0.1)},
        nominal_capacity=solph.Investment(
            ep_costs=0.1,
            minimum=32,
        ),
        initial_storage_level=0,
        balanced=False,
    )
    es.add(storage)

    model = solph.Model(es)
    results = model.solve()

    storage_inflow = results["flow"][(bus, storage)]
    assert list(storage_inflow) == 10 * [2]

    invest_capacity = results["storage_capacity"][storage]
    assert invest_capacity[0] == pytest.approx(32)

    storage_content = list(results["storage_content"][storage])
    assert storage_content == pytest.approx([i * 2 for i in range(0, 11)])


def test_invest_content_minimum_nonconvex():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(
            year=2023,
            number=10,
        ),
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        "storage",
        inputs={bus: solph.Flow(nominal_capacity=2, variable_costs=0.1)},
        outputs={bus: solph.Flow(nominal_capacity=0.1, variable_costs=0.1)},
        nominal_capacity=solph.Investment(
            ep_costs=0.1,
            maximum=42,
            minimum=32,
            nonconvex=True,
        ),
        balanced=False,
    )
    es.add(storage)

    model = solph.Model(es)
    results = model.solve()

    storage_inflow = results["flow"][(bus, storage)]
    assert list(storage_inflow) == 10 * [0]

    assert results["storage_capacity"][storage][0] == pytest.approx(0)

    storage_content = list(results["storage_content"][storage])
    assert storage_content == pytest.approx(11 * [0])


def test_invest_content_maximum():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(
            year=2023,
            number=10,
        ),
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        "storage",
        inputs={
            bus: solph.Flow(
                nominal_capacity=2,
                variable_costs=[-2 + i * 0.01 for i in range(0, 10)],
            )
        },
        outputs={bus: solph.Flow(nominal_capacity=0.1, variable_costs=0.1)},
        nominal_capacity=solph.Investment(
            ep_costs=0.1,
            maximum=10,
        ),
        initial_storage_level=0,
        balanced=False,
    )
    es.add(storage)

    model = solph.Model(es)
    results = model.solve()

    invest_capacity = results["storage_capacity"][storage]
    assert invest_capacity[0] == pytest.approx(10)

    storage_content = list(results["storage_content"][storage])
    assert storage_content == pytest.approx(
        [min(i * 1.9, 10) for i in range(0, 11)]
    )


# --- BEGIN: The following code can be removed for versions >= v0.7 ---
def test_capacity_keyword_wrapper_warning():
    with pytest.warns(FutureWarning, match="nominal_storage_capacity"):
        bus = solph.Bus()
        _ = solph.components.GenericStorage(
            nominal_storage_capacity=5,
            inputs={bus: solph.Flow()},
            outputs={bus: solph.Flow()},
        )


def test_capacity_keyword_wrapper_error():
    with pytest.raises(AttributeError, match="nominal_storage_capacity"):
        bus = solph.Bus()
        _ = solph.components.GenericStorage(
            nominal_storage_capacity=5,
            nominal_capacity=5,
            inputs={bus: solph.Flow()},
            outputs={bus: solph.Flow()},
        )


def test_soc_dependent_charging_with_investment():
    with pytest.raises(
        NotImplementedError, match="has to be fixed not variable"
    ):
        bus = solph.Bus()
        _ = solph.components.GenericStorage(
            label="storage",
            inputs={bus: solph.Flow()},
            outputs={bus: solph.Flow()},
            nominal_capacity=solph.Investment(),
            constant_soc_until=0.4,
            fraction_saturation_charging=0.2,
        )


def test_soc_dependent_charging_without_inputs():
    with pytest.raises(NotImplementedError, match="adding Flows later"):
        bus = solph.Bus()
        _ = solph.components.GenericStorage(
            label="storage",
            inputs={bus: "This is not a Flow"},
            outputs={bus: solph.Flow()},
            nominal_capacity=1,
            constant_soc_until=0.4,
            fraction_saturation_charging=0.2,
        )


def test_soc_dependent_charging():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(
            year=2023,
            number=10,
        ),
        infer_last_interval=False,
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        label="Constant",
        inputs={bus: solph.Flow(10, variable_costs=-1)},
        outputs={bus: solph.Flow(10, variable_costs=2)},
        nominal_capacity=100,
        balanced=False,
    )
    storage_new = solph.components.GenericStorage(
        label="SOC-dependent",
        inputs={bus: solph.Flow(10, variable_costs=-1)},
        outputs={bus: solph.Flow(10, variable_costs=2)},
        nominal_capacity=100,
        balanced=False,
        constant_soc_until=0.2,
        fraction_saturation_charging=0.3,
    )
    es.add(storage, storage_new)

    model = solph.Model(es)
    results = model.solve("cbc")
    cols = sorted([c for c in results["flow"].columns if bus == c[0]])
    assert results["flow"][cols].iloc[0].to_list() == [10.0, 10.0]
    assert results["flow"][cols].iloc[-1].round(2).to_list() == [10.0, 5.11]

    storage_content = results["storage_content"].sort_index(axis=1)
    assert storage_content.iloc[0].to_list() == [0.0, 0.0]
    assert storage_content.iloc[-1].round(2).to_list() == [100.0, 75.87]


def test_invest_min_storage_level_only_at_last_timepoint():
    es = solph.EnergySystem(
        timeindex=solph.create_time_index(year=2023, number=4),
        infer_last_interval=False,
    )

    bus = solph.Bus("slack_bus", balanced=False)
    es.add(bus)

    storage = solph.components.GenericStorage(
        "storage",
        inputs={bus: solph.Flow(nominal_capacity=50)},
        outputs={bus: solph.Flow(nominal_capacity=50)},
        nominal_capacity=solph.Investment(
            ep_costs=10, existing=100, maximum=0
        ),
        min_storage_level=[0, 0, 0, 0, 0.5],
        balanced=False,
    )
    es.add(storage)

    model = solph.Model(es)
    block = model.GenericInvestmentStorageBlock

    assert storage in block.MIN_INVESTSTORAGES
    assert (storage, 4) in block.min_storage_content


def _tsam_energy_system():
    with pytest.warns(ExperimentalFeatureWarning, match="tsa_parameters"):
        es = solph.EnergySystem(
            timeindex=pd.date_range("2022-01-01", periods=4, freq="h"),
            tsa_parameters={
                "timesteps_per_period": 2,
                "order": [0, 1, 0, 1],
            },
            infer_last_interval=True,
        )
    bus = solph.Bus(label="electricity")
    es.add(bus)
    return es, bus


def test_invest_storage_tsam_balanced():
    """A balanced storage must not end the horizon emptier than it starts.

    Without the constraint, the storage could start full and supply the
    demand with energy it never had to buy.
    """
    es, bus = _tsam_energy_system()
    grid = solph.components.Source(
        label="grid", outputs={bus: solph.Flow(variable_costs=100)}
    )
    demand = solph.components.Sink(
        label="demand", inputs={bus: solph.Flow(fix=5, nominal_capacity=1)}
    )
    storage = solph.components.GenericStorage(
        label="storage",
        inputs={bus: solph.Flow()},
        outputs={bus: solph.Flow()},
        nominal_capacity=solph.Investment(ep_costs=1),
        balanced=True,
    )
    es.add(grid, demand, storage)
    model = solph.Model(es)
    model.solve()

    block = model.GenericInvestmentStorageBlock
    assert block.inter_storage_content[
        storage, model.CLUSTERS_OFFSET.at(-1)
    ].value == pytest.approx(
        block.inter_storage_content[storage, model.CLUSTERS_OFFSET.at(1)].value
    )
    grid_energy = sum(
        model.flow[grid, bus, t].value * model.tsam_weighting[t]
        for t in model.TIMESTEPS
    )
    # 8 hours with a demand of 5 can only be supplied by the grid.
    assert grid_energy == pytest.approx(40)
    assert block.invest[storage, 0].value == pytest.approx(0)


def test_invest_storage_tsam_initial_storage_level():
    """The initial storage level applies to the invested capacity."""
    es, bus = _tsam_energy_system()
    pv = solph.components.Source(
        label="pv",
        outputs={bus: solph.Flow(fix=[10, 0, 10, 0], nominal_capacity=1)},
    )
    grid = solph.components.Source(
        label="grid", outputs={bus: solph.Flow(variable_costs=100)}
    )
    demand = solph.components.Sink(
        label="demand", inputs={bus: solph.Flow(fix=5, nominal_capacity=1)}
    )
    excess = solph.components.Sink(label="excess", inputs={bus: solph.Flow()})
    storage = solph.components.GenericStorage(
        label="storage",
        inputs={bus: solph.Flow()},
        outputs={bus: solph.Flow()},
        nominal_capacity=solph.Investment(ep_costs=1),
        initial_storage_level=0.5,
    )
    es.add(pv, grid, demand, excess, storage)
    model = solph.Model(es)
    model.solve()

    block = model.GenericInvestmentStorageBlock
    # The storage starts half full and has to take 5 units of PV surplus
    # during the day to cover the night, so it needs a capacity of 10.
    assert block.invest[storage, 0].value == pytest.approx(10)
    assert block.inter_storage_content[storage, 0].value == pytest.approx(5)
