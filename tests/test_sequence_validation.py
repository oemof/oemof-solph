# -*- coding: utf-8 -*-

"""Tests for validating parameter sequence lengths during Model creation.

SPDX-FileCopyrightText: Junhao Chen

SPDX-License-Identifier: MIT
"""

import warnings

import pandas as pd
import pytest
from oemof.tools.debugging import ExperimentalFeatureWarning

from oemof import solph


def _make_single_period_es(n_timesteps=4):
    idx = pd.date_range("2024-01-01", periods=n_timesteps, freq="h")
    return solph.EnergySystem(timeindex=idx, infer_last_interval=True)


def _make_multi_period_es():
    idx = pd.date_range("2024-01-01", periods=4, freq="h")
    investment_times = [
        pd.Timestamp("2024-01-01 00:00"),
        pd.Timestamp("2024-01-01 02:00"),
        pd.Timestamp("2024-01-01 04:00"),
    ]
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ExperimentalFeatureWarning)
        return solph.EnergySystem(
            timeindex=idx,
            infer_last_interval=True,
            investment_times=investment_times,
        )


@pytest.mark.parametrize(
    "attr,kwargs",
    [
        ("fix", {"nominal_capacity": 10, "fix": [0.5, 0.5]}),
        ("minimum", {"nominal_capacity": 10, "minimum": [0.1, 0.2]}),
        ("maximum", {"nominal_capacity": 10, "maximum": [0.8, 0.9]}),
        ("variable_costs", {"variable_costs": [1, 2]}),
        (
            "positive_gradient_limit",
            {"nominal_capacity": 10, "positive_gradient_limit": [0.5, 0.5]},
        ),
        (
            "negative_gradient_limit",
            {"nominal_capacity": 10, "negative_gradient_limit": [0.5, 0.5]},
        ),
    ],
)
def test_flow_timestep_sequence_too_short_raises(attr, kwargs):
    es = _make_single_period_es(n_timesteps=4)
    bus = solph.buses.Bus(label="bus")
    src = solph.components.Source(
        label="src", outputs={bus: solph.flows.Flow(**kwargs)}
    )
    es.add(bus, src)

    with pytest.raises(
        ValueError,
        match=(
            rf"Length of Flow \('src', 'bus'\)\.{attr} is 2, expected 4\."
        ),
    ):
        solph.Model(es)


@pytest.mark.parametrize(
    "attr,kwargs",
    [
        ("fix", {"nominal_capacity": 10, "fix": [0.5] * 6}),
        ("minimum", {"nominal_capacity": 10, "minimum": [0.1] * 6}),
        ("maximum", {"nominal_capacity": 10, "maximum": [0.8] * 6}),
        ("variable_costs", {"variable_costs": [1] * 6}),
        (
            "positive_gradient_limit",
            {"nominal_capacity": 10, "positive_gradient_limit": [0.5] * 6},
        ),
        (
            "negative_gradient_limit",
            {"nominal_capacity": 10, "negative_gradient_limit": [0.5] * 6},
        ),
    ],
)
def test_flow_timestep_sequence_too_long_warns_once(attr, kwargs):
    es = _make_single_period_es(n_timesteps=4)
    bus = solph.buses.Bus(label="bus")
    src = solph.components.Source(
        label="src", outputs={bus: solph.flows.Flow(**kwargs)}
    )
    es.add(bus, src)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        solph.Model(es)

    future_msgs = [
        str(w.message) for w in caught if issubclass(w.category, FutureWarning)
    ]
    expected = (
        f"Sequence longer than needed for Flow ('src', 'bus').{attr}"
        " (6 items instead of 4)."
    )
    matches = [msg for msg in future_msgs if expected in msg]
    assert len(matches) == 1


def test_flow_nominal_capacity_period_length_validation():
    es = _make_multi_period_es()
    bus = solph.buses.Bus(label="bus")
    src = solph.components.Source(
        label="src", outputs={bus: solph.flows.Flow(nominal_capacity=[10])}
    )
    es.add(bus, src)

    with pytest.raises(
        ValueError,
        match=(
            r"Length of Flow \('src', 'bus'\)\.nominal_capacity "
            r"is 1, expected 2\."
        ),
    ):
        solph.Model(es)

    es_long = _make_multi_period_es()
    bus2 = solph.buses.Bus(label="bus")
    src2 = solph.components.Source(
        label="src",
        outputs={bus2: solph.flows.Flow(nominal_capacity=[10, 20, 30])},
    )
    es_long.add(bus2, src2)

    with pytest.warns(
        FutureWarning,
        match=(
            r"Sequence longer than needed for "
            r"Flow \('src', 'bus'\)\.nominal_capacity "
            r"\(3 items instead of 2\)"
        ),
    ):
        solph.Model(es_long)


@pytest.mark.parametrize(
    "attr,nc_kwargs",
    [
        ("startup_costs", {"startup_costs": [1, 2]}),
        ("shutdown_costs", {"shutdown_costs": [1, 2]}),
        ("activity_costs", {"activity_costs": [1, 2]}),
        ("inactivity_costs", {"inactivity_costs": [1, 2]}),
        ("minimum_uptime", {"minimum_uptime": [1, 1]}),
        ("minimum_downtime", {"minimum_downtime": [1, 1]}),
        ("positive_gradient_limit", {"positive_gradient_limit": [0.5, 0.5]}),
        ("negative_gradient_limit", {"negative_gradient_limit": [0.5, 0.5]}),
    ],
)
def test_nonconvex_sequence_too_short_raises(attr, nc_kwargs):
    es = _make_single_period_es(n_timesteps=4)
    bus = solph.buses.Bus(label="bus")
    src = solph.components.Source(
        label="src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=10,
                nonconvex=solph.NonConvex(**nc_kwargs),
            )
        },
    )
    es.add(bus, src)

    with pytest.raises(
        ValueError,
        match=(
            rf"Length of Flow \('src', 'bus'\)\.nonconvex\.{attr} "
            r"is 2, expected 4\."
        ),
    ):
        solph.Model(es)


@pytest.mark.parametrize(
    "attr,nc_kwargs",
    [
        ("startup_costs", {"startup_costs": [1] * 6}),
        ("shutdown_costs", {"shutdown_costs": [1] * 6}),
        ("activity_costs", {"activity_costs": [1] * 6}),
        ("inactivity_costs", {"inactivity_costs": [1] * 6}),
    ],
)
def test_nonconvex_cost_sequence_too_long_warns_once(attr, nc_kwargs):
    es = _make_single_period_es(n_timesteps=4)
    bus = solph.buses.Bus(label="bus")
    src = solph.components.Source(
        label="src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=10,
                nonconvex=solph.NonConvex(**nc_kwargs),
            )
        },
    )
    es.add(bus, src)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        solph.Model(es)

    expected = (
        f"Sequence longer than needed for Flow ('src', 'bus').nonconvex.{attr}"
        " (6 items instead of 4)."
    )
    matches = [
        str(w.message)
        for w in caught
        if issubclass(w.category, FutureWarning) and expected in str(w.message)
    ]
    assert len(matches) == 1


@pytest.mark.parametrize(
    "attr,inv_kwargs",
    [
        ("ep_costs", {"ep_costs": [10]}),
        ("existing", {"existing": [5]}),
        ("minimum", {"minimum": [1]}),
        ("maximum", {"maximum": [50]}),
        ("offset", {"nonconvex": True, "maximum": [50, 50], "offset": [5]}),
        ("lifetime", {"lifetime": [2]}),
    ],
)
def test_flow_investment_period_sequence_too_short_raises(attr, inv_kwargs):
    es = _make_multi_period_es()
    bus = solph.buses.Bus(label="bus")
    src = solph.components.Source(
        label="src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(**inv_kwargs)
            )
        },
    )
    es.add(bus, src)

    with pytest.raises(
        ValueError,
        match=(
            rf"Length of Flow \('src', 'bus'\)\.investment\.{attr} "
            r"is 1, expected 2\."
        ),
    ):
        solph.Model(es)


@pytest.mark.parametrize(
    "attr,storage_kwargs,expected_len",
    [
        ("loss_rate", {"loss_rate": [0.01, 0.01]}, 4),
        (
            "inflow_conversion_factor",
            {"inflow_conversion_factor": [0.9, 0.9]},
            4,
        ),
        (
            "outflow_conversion_factor",
            {"outflow_conversion_factor": [0.9, 0.9]},
            4,
        ),
        ("fixed_losses_absolute", {"fixed_losses_absolute": [0.1, 0.1]}, 4),
        ("fixed_losses_relative", {"fixed_losses_relative": [0.01, 0.01]}, 4),
        ("storage_costs", {"storage_costs": [1.0, 1.0]}, 4),
        ("min_storage_level", {"min_storage_level": [0.1, 0.1, 0.1, 0.1]}, 5),
        ("max_storage_level", {"max_storage_level": [0.9, 0.9, 0.9, 0.9]}, 5),
    ],
)
def test_storage_sequence_too_short_raises(attr, storage_kwargs, expected_len):
    es = _make_single_period_es(n_timesteps=4)
    bus = solph.buses.Bus(label="bus")
    storage = solph.components.GenericStorage(
        label="stor",
        nominal_capacity=100,
        inputs={bus: solph.flows.Flow()},
        outputs={bus: solph.flows.Flow()},
        **storage_kwargs,
    )
    es.add(bus, storage)

    actual_len = len(storage_kwargs[attr])
    with pytest.raises(
        ValueError,
        match=(
            rf"Length of Node 'stor'\.{attr} "
            rf"is {actual_len}, expected {expected_len}\."
        ),
    ):
        solph.Model(es)


def test_storage_costs_too_long_warns_once():
    es = _make_single_period_es(n_timesteps=4)
    bus = solph.buses.Bus(label="bus")
    storage = solph.components.GenericStorage(
        label="stor",
        nominal_capacity=100,
        inputs={bus: solph.flows.Flow()},
        outputs={bus: solph.flows.Flow()},
        storage_costs=[0.1] * 6,
    )
    es.add(bus, storage)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        solph.Model(es)

    expected = (
        "Sequence longer than needed for Node 'stor'.storage_costs"
        " (6 items instead of 4)."
    )
    matches = [
        str(w.message)
        for w in caught
        if issubclass(w.category, FutureWarning) and expected in str(w.message)
    ]
    assert len(matches) == 1


@pytest.mark.parametrize(
    "attr,storage_kwargs",
    [
        (
            "invest_relation_input_capacity",
            {"invest_relation_input_capacity": [0.5]},
        ),
        (
            "invest_relation_output_capacity",
            {"invest_relation_output_capacity": [0.5]},
        ),
        (
            "invest_relation_input_output",
            {"invest_relation_input_output": [1.0]},
        ),
    ],
)
def test_storage_invest_relation_period_too_short_raises(attr, storage_kwargs):
    es = _make_multi_period_es()
    bus = solph.buses.Bus(label="bus")
    storage = solph.components.GenericStorage(
        label="stor",
        nominal_capacity=solph.Investment(ep_costs=[10, 10]),
        inputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(ep_costs=[1, 1])
            )
        },
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=solph.Investment(ep_costs=[1, 1])
            )
        },
        **storage_kwargs,
    )
    es.add(bus, storage)

    with pytest.raises(
        ValueError,
        match=rf"Length of Node 'stor'\.{attr} is 1, expected 2\.",
    ):
        solph.Model(es)


def test_storage_investment_attr_too_short_raises():
    es = _make_multi_period_es()
    bus = solph.buses.Bus(label="bus")
    storage = solph.components.GenericStorage(
        label="stor",
        nominal_capacity=solph.Investment(ep_costs=[10]),
        inputs={bus: solph.flows.Flow()},
        outputs={bus: solph.flows.Flow()},
    )
    es.add(bus, storage)

    with pytest.raises(
        ValueError,
        match=(
            r"Length of Node 'stor'\.investment\.ep_costs "
            r"is 1, expected 2\."
        ),
    ):
        solph.Model(es)


@pytest.mark.parametrize(
    "attr", ["loss_rate", "min_storage_level", "max_storage_level"]
)
def test_storage_tsam_mode_validates_against_cluster_length(attr):
    tindex = pd.date_range("2024-01-01", periods=4, freq="h")
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", ExperimentalFeatureWarning)
        es = solph.EnergySystem(
            timeindex=tindex,
            tsa_parameters={
                "timesteps_per_period": 2,
                "order": [0, 1, 1, 0],
            },
            infer_last_interval=True,
        )
    bus = solph.buses.Bus(label="bus")
    storage = solph.components.GenericStorage(
        label="stor",
        nominal_capacity=100,
        inputs={bus: solph.flows.Flow()},
        outputs={bus: solph.flows.Flow()},
        **{attr: [0.01] * 4},
    )
    es.add(bus, storage)

    # 4 cluster entries x 2 timesteps = 8 disaggregated timesteps
    with pytest.raises(
        ValueError,
        match=rf"Length of Node 'stor'\.{attr} is 4, expected 8\.",
    ):
        solph.Model(es)


def test_converter_and_link_conversion_factors_validation():
    es = _make_single_period_es(n_timesteps=4)
    b1 = solph.buses.Bus(label="b1")
    b2 = solph.buses.Bus(label="b2")
    conv = solph.components.Converter(
        label="conv",
        inputs={b1: solph.flows.Flow()},
        outputs={b2: solph.flows.Flow()},
        conversion_factors={b2: [0.5, 0.6]},
    )
    es.add(b1, b2, conv)

    with pytest.raises(
        ValueError,
        match=(
            r"Length of Node 'conv'\.conversion_factors\['b2'\] "
            r"is 2, expected 4\."
        ),
    ):
        solph.Model(es)

    es_link = _make_single_period_es(n_timesteps=4)
    b3 = solph.buses.Bus(label="b3")
    b4 = solph.buses.Bus(label="b4")
    link = solph.components.Link(
        label="link",
        inputs={b3: solph.flows.Flow(), b4: solph.flows.Flow()},
        outputs={b3: solph.flows.Flow(), b4: solph.flows.Flow()},
        conversion_factors={(b3, b4): [0.9, 0.9], (b4, b3): 0.9},
    )
    es_link.add(b3, b4, link)

    with pytest.raises(
        ValueError,
        match=(
            r"Length of Node 'link'\.conversion_factors\[\('b3', 'b4'\)\] "
            r"is 2, expected 4\."
        ),
    ):
        solph.Model(es_link)


def test_offset_converter_and_variable_split_converter_validation():
    es_oc = _make_single_period_es(n_timesteps=4)
    b_in = solph.buses.Bus(label="in")
    b_out = solph.buses.Bus(label="out")
    oc = solph.components.OffsetConverter(
        label="oc",
        inputs={
            b_in: solph.flows.Flow(
                nominal_capacity=10,
                minimum=0.2,
                nonconvex=solph.NonConvex(),
            )
        },
        outputs={b_out: solph.flows.Flow()},
        conversion_factors={b_out: 0.5},
        normed_offsets={b_out: [0.1, 0.1]},
    )
    es_oc.add(b_in, b_out, oc)

    with pytest.raises(
        ValueError,
        match=(
            r"Length of Node 'oc'\.normed_offsets\['out'\] "
            r"is 2, expected 4\."
        ),
    ):
        solph.Model(es_oc)

    es_vsc = _make_single_period_es(n_timesteps=4)
    bgas = solph.buses.Bus(label="gas")
    bel = solph.buses.Bus(label="el")
    bth = solph.buses.Bus(label="th")
    vsc = solph.components.VariableSplitConverter(
        label="vsc",
        inputs={bgas: solph.flows.Flow(nominal_capacity=100)},
        outputs={bel: solph.flows.Flow(), bth: solph.flows.Flow()},
        conversion_factors={bel: [0.3, 0.3], bth: [0.5, 0.5]},
        conversion_factors_secondary_state={bel: [0.4, 0.4], bth: [0.1, 0.1]},
    )
    es_vsc.add(bgas, bel, bth, vsc)

    with pytest.raises(
        ValueError,
        match=(
            r"Length of Node 'vsc'\.conversion_factors\['el'\] "
            r"is 2, expected 4\."
        ),
    ):
        solph.Model(es_vsc)

    es_vsc2 = _make_single_period_es(n_timesteps=4)
    bgas2 = solph.buses.Bus(label="gas")
    bel2 = solph.buses.Bus(label="el")
    bth2 = solph.buses.Bus(label="th")
    vsc2 = solph.components.VariableSplitConverter(
        label="vsc2",
        inputs={bgas2: solph.flows.Flow(nominal_capacity=100)},
        outputs={bel2: solph.flows.Flow(), bth2: solph.flows.Flow()},
        conversion_factors={bel2: 0.3, bth2: 0.5},
        conversion_factors_secondary_state={
            bel2: [0.4, 0.4],
            bth2: [0.1, 0.1],
        },
    )
    es_vsc2.add(bgas2, bel2, bth2, vsc2)

    with pytest.raises(
        ValueError,
        match=(
            r"Length of Node 'vsc2'\.conversion_factors_secondary_state"
            r"\['el'\] is 2, expected 4\."
        ),
    ):
        solph.Model(es_vsc2)


def test_generic_chp_beta_and_custom_properties_validation():
    es = _make_single_period_es(n_timesteps=4)
    bgas = solph.buses.Bus(label="bgas")
    bel = solph.buses.Bus(label="bel")
    bth = solph.buses.Bus(label="bth")
    chp = solph.components.GenericCHP(
        label="chp",
        fuel_input={
            bgas: solph.flows.Flow(
                custom_properties={"H_L_FG_share_max": [0.18] * 4}
            )
        },
        electrical_output={
            bel: solph.flows.Flow(
                custom_properties={
                    "P_max_woDH": [150.0] * 4,
                    "P_min_woDH": [70.0] * 4,
                    "Eta_el_max_woDH": [0.52] * 4,
                    "Eta_el_min_woDH": [0.44] * 4,
                }
            )
        },
        heat_output={
            bth: solph.flows.Flow(custom_properties={"Q_CW_min": [10.0] * 4})
        },
        beta=[0.12, 0.12],
        back_pressure=False,
    )
    es.add(bgas, bel, bth, chp)

    with pytest.raises(
        ValueError,
        match=r"Length of Node 'chp'\.beta is 2, expected 4\.",
    ):
        solph.Model(es)

    es2 = _make_single_period_es(n_timesteps=4)
    bgas2 = solph.buses.Bus(label="bgas")
    bel2 = solph.buses.Bus(label="bel")
    bth2 = solph.buses.Bus(label="bth")
    chp2 = solph.components.GenericCHP(
        label="chp",
        fuel_input={
            bgas2: solph.flows.Flow(
                custom_properties={"H_L_FG_share_max": [0.18] * 4}
            )
        },
        electrical_output={
            bel2: solph.flows.Flow(
                custom_properties={
                    "P_max_woDH": pd.Series([150.0, 150.0]),
                    "P_min_woDH": pd.Series([70.0, 70.0]),
                    "Eta_el_max_woDH": pd.Series([0.52, 0.52]),
                    "Eta_el_min_woDH": pd.Series([0.44, 0.44]),
                }
            )
        },
        heat_output={
            bth2: solph.flows.Flow(custom_properties={"Q_CW_min": [10.0] * 4})
        },
        beta=[0.12] * 4,
        back_pressure=False,
    )
    es2.add(bgas2, bel2, bth2, chp2)

    with pytest.raises(
        ValueError,
        match=(
            r"Length of Node 'chp'\.electrical_output\['P_max_woDH'\] "
            r"is 2, expected 4\."
        ),
    ):
        solph.Model(es2)


def test_auto_construct_false_validates_in_add_parent_block_sets():
    es = _make_single_period_es(n_timesteps=4)
    bus = solph.buses.Bus(label="bus")
    src = solph.components.Source(
        label="src",
        outputs={bus: solph.flows.Flow(nominal_capacity=10, fix=[0.5, 0.5])},
    )
    es.add(bus, src)

    model = solph.Model(es, auto_construct=False)
    with pytest.raises(
        ValueError,
        match=r"Length of Flow \('src', 'bus'\)\.fix is 2, expected 4\.",
    ):
        model._add_parent_block_sets()


@pytest.mark.parametrize("solver", ["cbc", "highs"])
def test_exact_length_sequences_build_without_warnings_and_solve(solver):
    es = _make_single_period_es(n_timesteps=4)
    bus = solph.buses.Bus(label="bus")
    src = solph.components.Source(
        label="src",
        outputs={
            bus: solph.flows.Flow(
                nominal_capacity=[100],
                variable_costs=[10, 20, 15, 5],
                maximum=[1.0, 1.0, 1.0, 1.0],
                minimum=[0.0, 0.0, 0.0, 0.0],
            )
        },
    )
    sink = solph.components.Sink(
        label="sink",
        inputs={
            bus: solph.flows.Flow(
                nominal_capacity=50,
                fix=[0.2, 0.4, 0.6, 0.8],
            )
        },
    )
    storage = solph.components.GenericStorage(
        label="stor",
        nominal_capacity=40,
        inputs={bus: solph.flows.Flow(nominal_capacity=20)},
        outputs={bus: solph.flows.Flow(nominal_capacity=20)},
        loss_rate=[0.01, 0.01, 0.01, 0.01],
        inflow_conversion_factor=[0.95, 0.95, 0.95, 0.95],
        outflow_conversion_factor=[0.95, 0.95, 0.95, 0.95],
        min_storage_level=[0.0, 0.0, 0.0, 0.0, 0.0],
        max_storage_level=[1.0, 1.0, 1.0, 1.0, 1.0],
        storage_costs=[0.0, 0.0, 0.0, 0.0],
    )
    es.add(bus, src, sink, storage)

    with warnings.catch_warnings(record=True) as caught:
        warnings.simplefilter("always")
        model = solph.Model(es)

    seq_warnings = [
        w
        for w in caught
        if issubclass(w.category, FutureWarning)
        and "Sequence longer than needed" in str(w.message)
    ]
    assert seq_warnings == []

    res = model.solve(solver=solver)
    assert res.solver["optimal"]
