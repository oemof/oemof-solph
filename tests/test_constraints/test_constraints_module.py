# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

import numpy as np
import pandas as pd
import pytest
from oemof.tools.debugging import ExperimentalFeatureWarning

from oemof import solph


def test_integral_limit():
    periods = 5
    integral_limit1 = 250
    low_emission_flow_limit = 500
    integral_weight1 = 0.8
    integral_weight3 = 1.0
    emission_factor_low = 0.5
    emission_factor_high = 1
    high_emission_flow_limit = 200
    emission_limit = (
        emission_factor_low * low_emission_flow_limit
        + emission_factor_high * high_emission_flow_limit
    )

    date_time_index = pd.date_range("1/1/2012", periods=periods, freq="h")
    energysystem = solph.EnergySystem(
        timeindex=date_time_index,
        infer_last_interval=True,
    )
    bel = solph.buses.Bus(label="electricityBus", balanced=False)
    flow1 = solph.flows.Flow(
        nominal_capacity=100,
        custom_properties={
            "my_factor": integral_weight1,
            "emission_factor": emission_factor_low,
        },
        variable_costs=-1,
    )
    flow2 = solph.flows.Flow(
        nominal_capacity=50,
        variable_costs=-0.5,
    )
    flow3 = solph.flows.Flow(
        nominal_capacity=100,
        custom_properties={
            "my_factor": integral_weight3,
            "emission_factor": emission_factor_low,
        },
        variable_costs=-0.5,
    )
    flow4 = solph.flows.Flow(
        nominal_capacity=500,
        custom_properties={
            "emission_factor": emission_factor_high,
        },
        variable_costs=-0.1,
    )

    src1 = solph.components.Source(label="source1", outputs={bel: flow1})
    src2 = solph.components.Source(label="source2", outputs={bel: flow2})
    src3 = solph.components.Source(label="source3", outputs={bel: flow3})
    src4 = solph.components.Source(label="source4", outputs={bel: flow4})
    energysystem.add(bel, src1, src2, src3, src4)
    model = solph.Model(energysystem)

    # Note we do not consider flow3 for this constraint.
    flows_with_keyword = {
        (src1, bel): flow1,
    }

    solph.constraints.generic_integral_limit(
        model, "my_factor", flows_with_keyword, upper_limit=integral_limit1
    )
    solph.constraints.emission_limit(
        model,
        limit=emission_limit,
    )

    solph.constraints.generic_integral_limit(
        model,
        "my_factor",
        limit_name="limit_my_factor",
        upper_limit=low_emission_flow_limit,
    )

    results = model.solve()

    # total limeted to integral_limit1
    assert integral_weight1 * sum(
        results["flow"][(src1, bel)]
    ) == pytest.approx(integral_limit1)

    # unconstrained, full load all the time
    assert (
        np.array(results["flow"][(src2, bel)]) == np.full(periods, 50)
    ).all()

    # have my_factor, limited to low_emission_flow_limit
    assert integral_weight1 * sum(
        results["flow"][(src1, bel)]
    ) + integral_weight3 * sum(results["flow"][(src3, bel)]) == pytest.approx(
        low_emission_flow_limit
    )

    assert emission_factor_low * sum(
        results["flow"][(src1, bel)]
    ) + emission_factor_low * sum(
        results["flow"][(src3, bel)]
    ) + emission_factor_high * sum(
        results["flow"][(src4, bel)]
    ) == pytest.approx(
        emission_limit
    )


def test_integral_limit_tsam_weighting():
    """The limit has to count each typical period once per occurrence."""
    with pytest.warns(ExperimentalFeatureWarning, match="tsa_parameters"):
        energysystem = solph.EnergySystem(
            timeindex=pd.date_range("2022-01-01", periods=4, freq="h"),
            tsa_parameters={
                "timesteps_per_period": 2,
                "order": [1, 1, 1, 0],
            },
            infer_last_interval=True,
        )
    bel = solph.buses.Bus(label="electricityBus")
    dirty = solph.components.Source(
        label="dirty",
        outputs={
            bel: solph.flows.Flow(
                variable_costs=1,
                custom_properties={"emission_factor": 1},
            )
        },
    )
    clean = solph.components.Source(
        label="clean",
        outputs={bel: solph.flows.Flow(variable_costs=10)},
    )
    demand = solph.components.Sink(
        label="demand",
        inputs={bel: solph.flows.Flow(fix=1, nominal_capacity=10)},
    )
    energysystem.add(bel, dirty, clean, demand)
    model = solph.Model(energysystem)

    # The full horizon has 8 hours with a demand of 10 each.
    solph.constraints.emission_limit(model, limit=40)
    model.solve()

    weighted_emissions = sum(
        model.flow[dirty, bel, t].value * model.tsam_weighting[t]
        for t in model.TIMESTEPS
    )
    assert weighted_emissions == pytest.approx(40)
    assert model.integral_limit_emission_factor() == pytest.approx(40)
