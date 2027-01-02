# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

import pandas as pd
import pytest

from oemof import solph


def _model_with_two_storages(nominal_capacity):
    """8 units arrive in the last time step and can be stored or curtailed."""
    es = solph.EnergySystem(
        timeindex=pd.date_range("2025-01-01", periods=4, freq="h"),
        infer_last_interval=False,
    )
    bus = solph.buses.Bus(label="bus")
    pv = solph.components.Source(
        label="pv",
        outputs={bus: solph.flows.Flow(nominal_capacity=1, fix=[0, 0, 8])},
    )
    curtailment = solph.components.Sink(
        label="curtailment",
        inputs={bus: solph.flows.Flow(variable_costs=1)},
    )
    storages = [
        solph.components.GenericStorage(
            label=f"storage_{i}",
            nominal_capacity=nominal_capacity(),
            inputs={bus: solph.flows.Flow()},
            outputs={bus: solph.flows.Flow(variable_costs=0.1)},
            initial_storage_level=0,
            balanced=False,
        )
        for i in range(2)
    ]
    es.add(bus, pv, curtailment, *storages)
    return solph.Model(es), storages, (bus, curtailment)


@pytest.mark.parametrize(
    "nominal_capacity, block",
    [
        (lambda: 5, "GenericStorageBlock"),
        (
            lambda: solph.Investment(ep_costs=0.01),
            "GenericInvestmentStorageBlock",
        ),
    ],
    ids=["fixed capacity", "investment"],
)
def test_shared_limit_includes_last_time_point(nominal_capacity, block):
    model, storages, curtailment = _model_with_two_storages(nominal_capacity)

    solph.constraints.shared_limit(
        model,
        getattr(model, block).storage_content,
        "limit_storage",
        storages,
        [1, 1],
        upper_limit=5,
    )
    results = model.solve(solver="highs")

    content = results["storage_content"].sum(axis=1)
    assert content.tolist() == pytest.approx([0, 0, 0, 5])
    assert results["flow"][curtailment].tolist() == pytest.approx([0, 0, 3])

    limit = results["limit_storage"]
    assert limit.index.equals(results["storage_content"].index)
    assert limit.iloc[:, 0].tolist() == pytest.approx([0, 0, 0, 5])


def test_shared_limit_quantity_per_time_step():
    """A quantity without a value for the last time point still works."""
    model, storages, curtailment = _model_with_two_storages(lambda: 5)
    bus = curtailment[0]

    solph.constraints.shared_limit(
        model,
        model.flow,
        "limit_charging",
        [(bus, storage) for storage in storages],
        [1, 1],
        upper_limit=6,
    )
    results = model.solve(solver="highs")

    assert results["flow"][curtailment].tolist() == pytest.approx([0, 0, 2])
    assert results["limit_charging"].iloc[:, 0].tolist() == pytest.approx(
        [0, 0, 6]
    )
