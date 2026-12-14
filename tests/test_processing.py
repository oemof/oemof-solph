# SPDX-FileCopyrightText: oemof e.V. and contributors

# -*- coding: utf-8 -

"""Tests the processing module of solph.

This file is part of project oemof (github.com/oemof/oemof). It's copyrighted
by the contributors recorded in the version control history of the file,
available from its original location oemof/tests/test_processing.py

SPDX-License-Identifier: MIT
"""

import numpy as np
import pandas
import pytest
from oemof.tools.debugging import ExperimentalFeatureWarning
from pandas.testing import assert_frame_equal
from pandas.testing import assert_series_equal

from oemof.solph import EnergySystem
from oemof.solph import Investment
from oemof.solph import Model
from oemof.solph import processing
from oemof.solph import views
from oemof.solph.buses import Bus
from oemof.solph.components import Converter
from oemof.solph.components import GenericStorage
from oemof.solph.components import Sink
from oemof.solph.components import Source
from oemof.solph.flows import Flow


class TestParameterResult:
    @classmethod
    def setup_class(cls):
        cls.period = 24
        cls.es = EnergySystem(
            timeindex=pandas.date_range(
                "2016-01-01",
                periods=cls.period,
                freq="h",
            ),
            infer_last_interval=True,
        )

        # BUSSES
        b_el1 = Bus(label="b_el1")
        b_el2 = Bus(label="b_el2")
        b_diesel = Bus(label="b_diesel", balanced=False)
        cls.es.add(b_el1, b_el2, b_diesel)

        # TEST DIESEL:
        dg = Converter(
            label="diesel",
            inputs={b_diesel: Flow(variable_costs=2)},
            outputs={
                b_el1: Flow(
                    variable_costs=1, nominal_capacity=Investment(ep_costs=0.5)
                )
            },
            conversion_factors={b_el1: 2},
        )

        batt = GenericStorage(
            label="storage",
            inputs={
                b_el1: Flow(variable_costs=3, nominal_capacity=Investment())
            },
            outputs={
                b_el2: Flow(variable_costs=2.5, nominal_capacity=Investment())
            },
            loss_rate=0.00,
            initial_storage_level=0,
            invest_relation_input_capacity=1 / 6,
            invest_relation_output_capacity=1 / 6,
            inflow_conversion_factor=1,
            outflow_conversion_factor=0.8,
            nominal_capacity=Investment(ep_costs=0.4),
        )

        cls.demand_values = [0.0] + [100] * 23
        demand = Sink(
            label="demand_el",
            inputs={
                b_el2: Flow(
                    nominal_capacity=1,
                    fix=cls.demand_values,
                )
            },
        )
        cls.es.add(dg, batt, demand)
        cls.model_duals = Model(cls.es)
        cls.model_duals._receive_duals()
        cls.model_duals.solve()
        cls.model_cbc = Model(cls.es)
        cls.model_cbc.solve(solver="cbc")
        cls.model_cbc = Model(cls.es)
        cls.model_cbc.solve(solver="cbc")

    def test_energy_system_results(self):
        with pytest.warns(
            FutureWarning,
            match="EnergySystem.results is deprecated",
        ):
            self.es.results == self.es._results

    def test_mipgap(self):
        """Test that one can access the MIPGap."""
        with pytest.warns(FutureWarning, match="meta_results"):
            meta_cbc = processing.meta_results(self.model_cbc)
        assert "MIPGap" in meta_cbc["problem"]
        assert meta_cbc["problem"]["MIPGap"] == 0

        with pytest.warns(FutureWarning, match="meta_results"):
            meta_cbc = processing.meta_results(self.model_cbc)
        assert "MIPGap" in meta_cbc["problem"]
        assert meta_cbc["problem"]["MIPGap"] == 0

    def test_flows_with_none_exclusion(self):
        b_el2 = self.es.groups["b_el2"]
        demand = self.es.groups["demand_el"]
        param_results = processing.parameter_as_dict(
            self.es, exclude_none=True
        )
        assert_series_equal(
            param_results[(b_el2, demand)]["scalars"].sort_index(),
            pandas.Series(
                {
                    "bidirectional": False,
                    "integer": False,
                    "nominal_capacity": 1,
                    "maximum": 1,
                    "minimum": 0,
                    "variable_costs": 0,
                    "label": str(b_el2.outputs[demand].label),
                }
            ).sort_index(),
        )
        assert_frame_equal(
            param_results[(b_el2, demand)]["sequences"],
            pandas.DataFrame({"fix": self.demand_values}),
            check_like=True,
        )

    def test_flows_without_none_exclusion(self):
        b_el2 = self.es.groups["b_el2"]
        demand = self.es.groups["demand_el"]
        param_results = processing.parameter_as_dict(
            self.es, exclude_none=False
        )
        default_attributes = {
            "integer": False,
            "investment": None,
            "nominal_capacity": 1,
            "nonconvex": None,
            "bidirectional": False,
            "full_load_time_max": None,
            "full_load_time_min": None,
            "maximum": 1,
            "minimum": 0,
            "negative_gradient_limit": None,
            "positive_gradient_limit": None,
            "variable_costs": 0,
            "flow": None,
            "values": None,
            "label": str(b_el2.outputs[demand].label),
        }
        assert_series_equal(
            param_results[(b_el2, demand)]["scalars"].sort_index(),
            pandas.Series(default_attributes).sort_index(),
        )
        sequences_attributes = {
            "fix": self.demand_values,
        }

        assert_frame_equal(
            param_results[(b_el2, demand)]["sequences"],
            pandas.DataFrame(sequences_attributes),
            check_like=True,
        )

    def test_nodes_with_none_exclusion(self):
        param_results = processing.parameter_as_dict(
            self.es, exclude_none=True
        )
        param_results = processing.convert_keys_to_strings(param_results)
        assert_series_equal(
            param_results[("storage", "None")]["scalars"],
            pandas.Series(
                {
                    "balanced": True,
                    "depth": 0,
                    "fixed_losses_absolute": 0,
                    "fixed_losses_relative": 0,
                    "inflow_conversion_factor": 1,
                    "initial_storage_level": 0,
                    "invest_relation_input_capacity": 1 / 6,
                    "invest_relation_output_capacity": 1 / 6,
                    "investment_ep_costs": 0.4,
                    "investment_existing": 0,
                    "investment_maximum": float("inf"),
                    "investment_minimum": 0,
                    "investment_nonconvex": False,
                    "investment_offset": 0,
                    "label": "storage",
                    "loss_rate": 0,
                    "max_storage_level": 1,
                    "min_storage_level": 0,
                    "outflow_conversion_factor": 0.8,
                }
            ),
        )
        assert_frame_equal(
            param_results[("storage", "None")]["sequences"], pandas.DataFrame()
        )

    def test_nodes_with_none_exclusion_old_name(self):
        param_results = processing.parameter_as_dict(
            self.es, exclude_none=True
        )
        param_results = processing.convert_keys_to_strings(
            param_results, keep_none_type=True
        )
        assert_series_equal(
            param_results[("storage", None)]["scalars"],
            pandas.Series(
                {
                    "balanced": True,
                    "depth": 0,
                    "fixed_losses_absolute": 0,
                    "fixed_losses_relative": 0,
                    "inflow_conversion_factor": 1,
                    "initial_storage_level": 0,
                    "invest_relation_input_capacity": 1 / 6,
                    "invest_relation_output_capacity": 1 / 6,
                    "investment_ep_costs": 0.4,
                    "investment_existing": 0,
                    "investment_maximum": float("inf"),
                    "investment_minimum": 0,
                    "investment_nonconvex": False,
                    "investment_offset": 0,
                    "label": "storage",
                    "loss_rate": 0,
                    "max_storage_level": 1,
                    "min_storage_level": 0,
                    "outflow_conversion_factor": 0.8,
                }
            ),
        )
        assert_frame_equal(
            param_results[("storage", None)]["sequences"], pandas.DataFrame()
        )

    def test_nodes_without_none_exclusion(self):
        diesel = self.es.groups["diesel"]
        param_results = processing.parameter_as_dict(
            self.es, exclude_none=False
        )
        assert_series_equal(
            param_results[(diesel, None)]["scalars"],
            pandas.Series(
                {
                    "depth": 0,
                    "label": "diesel",
                    "parent": None,
                    "conversion_factors_b_el1": 2,
                    "conversion_factors_b_diesel": 1,
                }
            ),
        )
        assert_frame_equal(
            param_results[(diesel, None)]["sequences"], pandas.DataFrame()
        )

    def test_nodes_with_excluded_attrs(self):
        diesel = self.es.groups["diesel"]
        param_results = processing.parameter_as_dict(
            self.es, exclude_attrs=["conversion_factors"]
        )
        assert_series_equal(
            param_results[(diesel, None)]["scalars"],
            pandas.Series(
                {
                    "depth": 0,
                    "label": "diesel",
                }
            ),
        )
        assert_frame_equal(
            param_results[(diesel, None)]["sequences"], pandas.DataFrame()
        )

    def test_model_results(self):
        results_processing = processing.results(self.model_cbc)
        with pytest.warns(
            FutureWarning,
            match=r"Model.results\(\) is deprecated.",
        ):
            results_model = self.model_cbc.results()

        # We just compare the keys as the nested values contain Series,
        # that do not define (global) equality. As the function is deprecated
        # anyway, this should be okay.
        assert results_processing.keys() == results_model.keys()

    def test_parameter_with_node_view(self):
        param_results = processing.parameter_as_dict(
            self.es, exclude_none=True
        )
        bel1 = views.node(param_results, "b_el1")
        assert (
            bel1["scalars"][[(("b_el1", "storage"), "variable_costs")]].values
            == 3
        )

        bel1_m = views.node(param_results, "b_el1", multiindex=True)
        assert bel1_m["scalars"][("b_el1", "storage", "variable_costs")] == 3

    def test_multiindex_sequences(self):
        results = processing.results(self.model_duals)
        bel1 = views.node(results, "b_el1", multiindex=True)
        assert (
            int(bel1["sequences"][("diesel", "b_el1", "flow")].sum()) == 2875
        )

    def test_error_from_nan_values(self):
        trsf = self.es.groups["diesel"]
        bus = self.es.groups["b_el1"]
        self.model_cbc.flow[trsf, bus, 5] = float("nan")
        with pytest.raises(ValueError):
            processing.results(self.model_cbc)

    def test_duals(self):
        results = processing.results(self.model_duals)
        bel = views.node(results, "b_el1", multiindex=True)
        assert int(bel["sequences"]["b_el1", "None", "duals"].sum()) == 48

    def test_node_weight_by_type(self):
        results = processing.results(self.model_duals)
        storage_content = views.node_weight_by_type(
            results, node_type=GenericStorage
        )
        assert (
            storage_content.sum().iloc[0] == pytest.approx(1437.5, abs=0.1)
        ).all()

    def test_output_by_type_view(self):
        results = processing.results(self.model_duals)
        converter_output = views.node_output_by_type(
            results, node_type=Converter
        )
        compare = views.node(results, "diesel", multiindex=True)["sequences"][
            ("diesel", "b_el1", "flow")
        ]
        assert converter_output.sum().iloc[0] == pytest.approx(compare.sum())

    def test_input_by_type_view(self):
        results = processing.results(self.model_duals)
        sink_input = views.node_input_by_type(results, node_type=Sink)
        compare = views.node(results, "demand_el", multiindex=True)
        assert sink_input.sum().iloc[0] == pytest.approx(
            compare["sequences"][("b_el2", "demand_el", "flow")].sum()
        )

    def test_net_storage_flow(self):
        results = processing.results(self.model_duals)
        storage_flow = views.net_storage_flow(
            results, node_type=GenericStorage
        )

        compare = views.node(results, "storage", multiindex=True)["sequences"]

        assert (
            (
                (
                    compare[("storage", "b_el2", "flow")]
                    - compare[("b_el1", "storage", "flow")]
                )
                .to_frame()
                .fillna(0)
                == storage_flow.values
            )
            .all()
            .iloc[0]
        )

    def test_output_by_type_view_empty(self):
        results = processing.results(self.model_duals)
        view = views.node_output_by_type(results, node_type=Flow)
        assert view is None

    def test_input_by_type_view_empty(self):
        results = processing.results(self.model_duals)
        view = views.node_input_by_type(results, node_type=Flow)
        assert view is None

    def test_net_storage_flow_empty(self):
        results = processing.results(self.model_duals)
        view = views.net_storage_flow(results, node_type=Sink)
        assert view is None
        view2 = views.net_storage_flow(results, node_type=Flow)
        assert view2 is None

    def test_node_weight_by_type_empty(self):
        results = processing.results(self.model_duals)
        view = views.node_weight_by_type(results, node_type=Flow)
        assert view is None


def test_meta_results_warns_and_works_with_highs():
    def _solved_meta_results_model(solver):
        es = EnergySystem(
            timeindex=pandas.date_range("2020-01-01", periods=3, freq="h"),
            infer_last_interval=True,
        )
        bus = Bus(label="bus")
        source = Source(label="source", outputs={bus: Flow(variable_costs=2)})
        sink = Sink(
            label="sink",
            inputs={bus: Flow(fix=[1, 2, 3], nominal_capacity=1)},
        )
        es.add(bus, source, sink)
        model = Model(es)
        results = model.solve(solver=solver)
        return model, results

    model, results = _solved_meta_results_model("highs")
    with pytest.warns(FutureWarning, match="meta_results"):
        meta = processing.meta_results(model)
    assert meta["objective"] == pytest.approx(12)
    assert meta["objective"] == pytest.approx(results.solver["objective"])
    assert set(meta) == {"objective", "problem", "solver"}
    assert meta["problem"]["MIPGap"] == pytest.approx(0)
    assert meta["solver"]["Termination condition"] == "optimal"


def test_set_sequences_index():
    idx = pandas.date_range("2020-01-01", periods=3, freq="h")

    exact = pandas.DataFrame({"flow": [1.0, 2.0, 3.0]})
    reindexed_exact = processing.set_sequences_index(exact, idx)
    assert list(reindexed_exact.index) == list(idx)

    longer = pandas.DataFrame({"storage_content": [1.0, 2.0, 3.0, 4.0]})
    reindexed_trimmed = processing.set_sequences_index(longer, idx)
    assert list(reindexed_trimmed.index) == list(idx)
    assert reindexed_trimmed["storage_content"].tolist() == [1.0, 2.0, 3.0]

    too_short = pandas.DataFrame({"flow": [1.0, 2.0]})
    with pytest.raises(ValueError, match="Results extraction failed!"):
        processing.set_sequences_index(too_short, idx)


def test_multi_period_results_extraction():
    t1 = pandas.date_range("2020-01-01", periods=5, freq="h")
    t2 = pandas.date_range("2021-01-01", periods=6, freq="h")
    timeindex = t1.union(t2)

    with pytest.warns(ExperimentalFeatureWarning):
        es = EnergySystem(
            timeindex=timeindex,
            investment_times=(timeindex[0], timeindex[5], timeindex[-1]),
            infer_last_interval=False,
        )

    b_el = Bus(label="el")
    sink = Sink(
        label="demand",
        inputs={b_el: Flow(fix=[10] * 10, nominal_capacity=1)},
    )
    src = Source(
        label="wind",
        outputs={
            b_el: Flow(
                nominal_capacity=Investment(
                    ep_costs=10, lifetime=10, maximum=100
                ),
                variable_costs=1,
            )
        },
    )
    stor = GenericStorage(
        label="storage",
        inputs={b_el: Flow()},
        outputs={b_el: Flow()},
        nominal_capacity=Investment(ep_costs=5, lifetime=10, maximum=50),
        balanced=False,
        initial_storage_level=0.0,
    )
    es.add(b_el, sink, src, stor)

    om = Model(es)
    om._receive_duals()
    om.solve(solver="highs")

    res = processing.results(om, remove_last_time_point=False)
    flow_seq = res[(src, b_el)]["sequences"]
    stor_seq = res[(stor, None)]["sequences"]
    flow_ps = res[(src, b_el)]["period_scalars"]
    stor_ps = res[(stor, None)]["period_scalars"]
    dual_seq = res[(b_el, None)]["sequences"]

    assert list(flow_seq.index) == list(es.timeindex)
    assert list(stor_seq.index) == list(es.timeindex)
    assert list(flow_seq.columns) == ["flow"]
    assert list(stor_seq.columns) == ["storage_content"]
    assert np.isnan(flow_seq["flow"].iloc[-1])
    assert flow_seq["flow"].iloc[:-1].tolist() == pytest.approx([10.0] * 10)
    assert not np.isnan(stor_seq["storage_content"].iloc[-1])
    assert set(flow_ps.columns) == {"invest", "nominal_capacity"}
    assert set(stor_ps.columns) == {"invest", "storage_capacity"}
    assert list(flow_ps.index) == [2020, 2021]
    assert list(stor_ps.index) == [2020, 2021]
    assert flow_ps.index.name == "period"
    assert flow_ps.loc[2020, "invest"] == pytest.approx(10.0)
    assert flow_ps.loc[2021, "nominal_capacity"] == pytest.approx(10.0)
    assert list(dual_seq.index) == list(es.timeindex[:-1])
    assert len(dual_seq["duals"]) == 10

    node_view = views.node(res, "el")
    assert "sequences" in node_view and "period_scalars" in node_view

    res_trimmed = processing.results(om, remove_last_time_point=True)
    flow_seq_trim = res_trimmed[(src, b_el)]["sequences"]
    stor_seq_trim = res_trimmed[(stor, None)]["sequences"]
    assert list(flow_seq_trim.index) == list(es.timeindex[:-1])
    assert list(stor_seq_trim.index) == list(es.timeindex[:-1])
    assert not flow_seq_trim["flow"].isna().any()
    assert not stor_seq_trim["storage_content"].isna().any()


def test_multi_period_results_nonconvex_and_infer_last_interval():
    timeindex = pandas.date_range("2020-01-01", periods=6, freq="h")
    with pytest.warns(ExperimentalFeatureWarning):
        es = EnergySystem(
            timeindex=timeindex,
            investment_times=(
                timeindex[0],
                timeindex[3],
                timeindex[-1] + pandas.Timedelta(hours=1),
            ),
            infer_last_interval=True,
        )

    b_el = Bus(label="el")
    sink = Sink(
        label="demand",
        inputs={b_el: Flow(fix=[5] * 6, nominal_capacity=1)},
    )
    src = Source(
        label="wind",
        outputs={
            b_el: Flow(
                nominal_capacity=Investment(
                    ep_costs=10,
                    nonconvex=True,
                    offset=2,
                    minimum=1,
                    maximum=50,
                ),
            )
        },
    )
    es.add(b_el, sink, src)

    om = Model(es)
    om.solve(solver="highs")

    res = processing.results(om)
    flow_seq = res[(src, b_el)]["sequences"]
    flow_ps = res[(src, b_el)]["period_scalars"]

    assert list(flow_seq.index) == list(es.timeindex)
    assert list(flow_seq.columns) == ["flow"]
    assert np.isnan(flow_seq["flow"].iloc[-1])
    assert set(flow_ps.columns) == {
        "invest",
        "invest_status",
        "nominal_capacity",
    }
