# -*- coding: utf-8 -*-

"""Solph Optimization Models.

SPDX-FileCopyrightText: Uwe Krien <krien@uni-bremen.de>
SPDX-FileCopyrightText: Simon Hilpert
SPDX-FileCopyrightText: Cord Kaldemeyer
SPDX-FileCopyrightText: gplssm
SPDX-FileCopyrightText: Patrik Schönfeldt
SPDX-FileCopyrightText: Saeed Sayadi
SPDX-FileCopyrightText: Johannes Kochems
SPDX-FileCopyrightText: Lennart Schürmann

SPDX-License-Identifier: MIT

"""

import logging
import warnings
from collections.abc import Iterable
from dataclasses import dataclass
from logging import getLogger

import pandas as pd
from pyomo import environ as po
from pyomo.contrib import appsi
from pyomo.opt import SolverFactory

from oemof.solph import EnergySystem
from oemof.solph import processing
from oemof.solph._plumbing import SequenceDict
from oemof.solph._plumbing import valid_sequence
from oemof.solph.buses._bus import BusBlock
from oemof.solph.components._converter import ConverterBlock
from oemof.solph.components._generic_chp import GenericCHP
from oemof.solph.components._generic_storage import GenericStorage
from oemof.solph.flows._invest_non_convex_flow_block import (
    InvestNonConvexFlowBlock,
)
from oemof.solph.flows._investment_flow_block import InvestmentFlowBlock
from oemof.solph.flows._non_convex_flow_block import NonConvexFlowBlock
from oemof.solph.flows._simple_flow_block import SimpleFlowBlock

from ._results import Results

_FLOW_TIMESTEP_ATTRS = (
    "fix",
    "maximum",
    "minimum",
    "variable_costs",
    "positive_gradient_limit",
    "negative_gradient_limit",
)
_FLOW_PERIOD_ATTRS = ("nominal_capacity",)
_NONCONVEX_TIMESTEP_ATTRS = (
    "activity_costs",
    "inactivity_costs",
    "minimum_downtime",
    "minimum_uptime",
    "negative_gradient_limit",
    "positive_gradient_limit",
    "shutdown_costs",
    "startup_costs",
)
_INVESTMENT_PERIOD_ATTRS = (
    "ep_costs",
    "existing",
    "maximum",
    "minimum",
    "offset",
    "lifetime",
)
_STORAGE_TIMESTEP_ATTRS = (
    "fixed_losses_absolute",
    "fixed_losses_relative",
    "inflow_conversion_factor",
    "outflow_conversion_factor",
    "storage_costs",
)
_STORAGE_LEVEL_ATTRS = (
    "min_storage_level",
    "max_storage_level",
)
_STORAGE_PERIOD_ATTRS = (
    "invest_relation_input_capacity",
    "invest_relation_input_output",
    "invest_relation_output_capacity",
)
_NODE_SEQUENCE_DICT_ATTRS = (
    "conversion_factors",
    "conversion_factors_secondary_state",
    "normed_offsets",
)
_GENERIC_CHP_CUSTOM_PROPS = (
    ("fuel_input", ("H_L_FG_share_max", "H_L_FG_share_min")),
    (
        "electrical_output",
        ("P_max_woDH", "P_min_woDH", "Eta_el_max_woDH", "Eta_el_min_woDH"),
    ),
    ("heat_output", ("Q_CW_min",)),
)


def _format_label(obj):
    if isinstance(obj, tuple):
        return tuple(getattr(item, "label", item) for item in obj)
    return getattr(obj, "label", obj)


class LoggingError(BaseException):
    """Raised when the wrong logging level is used."""

    pass


@dataclass
class SolverResults:
    """SolverResults holds the summary results of the solver run.

    Parameters
    ----------
    optimal : bool
        Whether the optimisation terminated with an optimal solution.
    status : str | int | None
        Solver status (e.g. ``ok`` or ``5``) returned by the solver.
    termination_condition : str | None
        Termination condition reported by the solver (e.g. ``"optimal"``).
    message : str | None
        Optional solver message.
    wallclock_time : float | None
        Wall-clock time the solver took to solve the problem in seconds.
    objective : float | None
        Objective function value of the solution.
    solver : str
        Name of the solver used (e.g. ``"cbc"``, ``"highs"``).
    gap : float | None
        Relative optimality gap of the solution, if available.
    best_feasible_objective : float | None
        Best feasible objective value found by the solver.
    best_objective_bound : float | None
        Best objective bound reported by the solver.
    """

    optimal: bool
    status: str | int | None
    termination_condition: str | None
    message: str | None
    wallclock_time: float | None
    objective: float | None
    solver: str
    gap: float | None
    best_feasible_objective: float | None
    best_objective_bound: float | None


class Model(po.ConcreteModel):
    """An energy system model for operational and/or investment
    optimization.

    Parameters
    ----------
    energysystem : EnergySystem object
        Object that holds the nodes of an oemof energy system graph.
    constraint_groups : list
        Solph looks for these groups in the given energy system and uses them
        to create the constraints of the optimization problem.
        Defaults to `Model.CONSTRAINT_GROUPS`
    auto_construct : boolean
        If this value is true, the set, variables, constraints, etc. are added,
        automatically when instantiating the model. For sequential model
        building process set this value to False
        and use methods `_add_parent_block_sets`,
        `_add_parent_block_variables`, `_add_blocks`, `_add_objective`

    Attributes
    ----------
    timeincrement : sequence
        Time increments
    flows : dict
        Flows of the model
    es : solph.EnergySystem
        Energy system of the model
    dual : `pyomo.core.base.suffix.Suffix` or None
        Store the dual variables of the model if pyomo suffix is set to IMPORT
    rc : `pyomo.core.base.suffix.Suffix` or None
        Store the reduced costs of the model if pyomo suffix is set to IMPORT


    **The following basic sets are created**:

    NODES
        A set with all nodes of the given energy system.

    TIMESTEPS
        A set with all timesteps of the given time horizon.

    CAPACITY_PERIODS
        A set with all investment periods of the given time horizon.

    TIMEINDEX
        A set with all time indices of the given time horizon, whereby
        time indices are defined as a tuple consisting of the period and the
        timestep. E.g. (2, 10) would be timestep 10 (which is exactly the same
        as in the TIMESTEPS set) and which is in period 2.

    FLOWS
        A 2 dimensional set with all flows. Index: `(source, target)`

    **The following basic variables are created**:

    flow
        Flow from source to target indexed by FLOWS, TIMEINDEX.
        Note: Bounds of this variable are set depending on attributes of
        the corresponding flow object.

    """

    CONSTRAINT_GROUPS = [
        BusBlock,
        ConverterBlock,
        InvestmentFlowBlock,
        SimpleFlowBlock,
        NonConvexFlowBlock,
        InvestNonConvexFlowBlock,
    ]

    def __init__(
        self,
        energysystem: EnergySystem,
        *,
        constraint_groups: list[po.ScalarBlock] = None,
        auto_construct: bool = True,
        debug: bool = False,
    ):
        super().__init__()

        # Check root logger. Due to a problem with pyomo the building of the
        # model will take up to a 100 times longer if the root logger is set
        # to DEBUG

        if getLogger().level <= 10 and debug is False:
            msg = (
                "The root logger level is 'DEBUG'.\nDue to a communication "
                "problem between solph and the pyomo package,\nusing the "
                "DEBUG level will slow down the modelling process by the "
                "factor ~100.\nIf you need the debug-logging you can "
                "initialise the Model with 'debug=True`\nYou should only do "
                "this for small models. To avoid the slow-down use the "
                "logger\nfunction of oemof.tools (read docstring) or "
                "change the level of the root logger:\n\nimport logging\n"
                "logging.getLogger().setLevel(logging.INFO)"
            )
            raise LoggingError(msg)

        # ########################  Arguments #################################

        self.es = energysystem
        self.timeincrement = self.es.timeincrement

        if constraint_groups is None:
            constraint_groups = []

        self._constraint_groups = (
            type(self).CONSTRAINT_GROUPS + constraint_groups
        )

        self._constraint_groups += [
            i
            for i in self.es.groups
            if hasattr(i, "CONSTRAINT_GROUP")
            and i not in self._constraint_groups
        ][
            ::-1
        ]  # invert to add constraints of subnodes first

        self.flows = self.es.flows()

        self.dual = None
        self.rc = None

        if auto_construct is True:
            self._construct()
        self._solver_results = None
        self.solver_return = None

    @property
    def solver_results(self):
        warnings.warn(
            "'solver_results' attribute is deprecated and will be removed in "
            "a future version. Use the 'solver' attribute of the Results "
            "object or 'solver_return' if you need the original return "
            "object.",
            FutureWarning,
            stacklevel=2,
        )
        return self._solver_results

    def _construct(self):
        """Construct a Model by adding parent block sets and variables
        as well as child blocks and variables to it.
        """
        self._add_parent_block_sets()
        self._add_parent_block_variables()
        self._add_child_blocks()
        self._add_objective()

    def _add_parent_block_sets(self):
        """Add all basic sets to the model, i.e. NODES, TIMESTEPS and FLOWS.
        Also create sets CAPACITY_PERIODS and TIMEINDEX used for
        formulti-period models.
        """
        self.nodes = list(self.es.nodes)

        # create set with all nodes
        self.NODES = po.Set(initialize=[n for n in self.nodes])

        if self.es.timeincrement is None:
            msg = (
                "The EnergySystem needs to have a valid 'timeincrement' "
                "attribute to build a model."
            )
            raise AttributeError(msg)

        # pyomo set for timesteps of optimization problem
        self.TIMESTEPS = po.Set(
            initialize=range(len(self.es.timeincrement)), ordered=True
        )
        self.TIMEPOINTS = po.Set(
            initialize=range(len(self.es.timeincrement) + 1), ordered=True
        )

        if self.es.transitional_single_period:
            self.TIMEINDEX = po.Set(
                initialize=list(
                    zip(
                        [0] * len(self.es.timeincrement),
                        range(len(self.es.timeincrement)),
                    )
                ),
                ordered=True,
            )
            self.CAPACITY_PERIODS = po.Set(initialize=[0], ordered=True)
        else:
            nested_list = [
                [k] * len(self.es.capacity_periods[k])
                for k in range(len(self.es.capacity_periods))
            ]
            flattened_list = [
                item for sublist in nested_list for item in sublist
            ]
            self.TIMEINDEX = po.Set(
                initialize=list(
                    zip(flattened_list, range(len(self.es.timeincrement)))
                ),
                ordered=True,
            )
            self.CAPACITY_PERIODS = po.Set(
                initialize=sorted(
                    list(set(range(len(self.es.capacity_periods))))
                ),
                ordered=True,
            )

        # (Re-)Map timesteps to periods
        timesteps_in_period = {p: [] for p in self.CAPACITY_PERIODS}
        for p, t in self.TIMEINDEX:
            timesteps_in_period[p].append(t)
        self.TIMESTEPS_IN_PERIOD = timesteps_in_period

        # Set up disaggregated timesteps from original timeseries
        self.TSAM_MODE = False
        if self.es.tsa_parameters is None:
            self.tsam_weighting = [1] * len(self.timeincrement)
        else:
            self.TSAM_MODE = True

            # Construct weighting from occurrences and order
            self.tsam_weighting = list(
                self.es.tsa_parameters[p]["occurrences"][k]
                for p in self.CAPACITY_PERIODS
                for k in range(len(self.es.tsa_parameters[p]["occurrences"]))
                for _ in range(self.es.tsa_parameters[p]["timesteps"])
            )
            self.CLUSTERS = po.Set(
                initialize=list(
                    range(
                        sum(
                            len(self.es.tsa_parameters[p]["order"])
                            for p in self.CAPACITY_PERIODS
                        )
                    )
                )
            )
            self.CLUSTERS_OFFSET = po.Set(
                initialize=list(
                    range(
                        sum(
                            len(self.es.tsa_parameters[p]["order"])
                            for p in self.CAPACITY_PERIODS
                        )
                        + 1
                    )
                )
            )
            self.TYPICAL_CLUSTERS = po.Set(
                initialize=[
                    (p, i)
                    for p in self.CAPACITY_PERIODS
                    for i in range(
                        len(self.es.tsa_parameters[p]["occurrences"])
                    )
                ]
            )

            self.TIMEINDEX_CLUSTER = self.get_cluster_index("order", 0)
            self.TIMEINDEX_TYPICAL_CLUSTER = self.get_cluster_index(
                "occurrences", 0
            )
            self.TIMEINDEX_TYPICAL_CLUSTER_OFFSET = self.get_cluster_index(
                "occurrences", 1
            )

        # previous timesteps
        previous_timesteps = [x - 1 for x in self.TIMESTEPS]
        previous_timesteps[0] = self.TIMESTEPS.last()

        self.previous_timesteps = dict(zip(self.TIMESTEPS, previous_timesteps))

        # pyomo set for all flows in the energy system graph
        self.FLOWS = po.Set(
            initialize=self.flows.keys(), ordered=True, dimen=2
        )

        self.BIDIRECTIONAL_FLOWS = po.Set(
            initialize=[k for (k, v) in self.flows.items() if v.bidirectional],
            ordered=True,
            dimen=2,
            within=self.FLOWS,
        )

        self.UNIDIRECTIONAL_FLOWS = po.Set(
            initialize=[
                k for (k, v) in self.flows.items() if not v.bidirectional
            ],
            ordered=True,
            dimen=2,
            within=self.FLOWS,
        )

        self._validate_sequence_lengths()

    def _validate_sequence_lengths(self):
        """Validate lengths of sequence-valued flow and node parameters
        against the model's timestep, timepoint, and capacity-period sets.
        """
        n_timesteps = len(self.TIMESTEPS)
        n_timepoints = len(self.TIMEPOINTS)
        n_periods = len(self.CAPACITY_PERIODS)
        if self.TSAM_MODE:
            tsam_len = max(
                (
                    self.get_timestep_from_tsam_timestep(p, i, g) + 1
                    for p, i, g in self.TIMEINDEX_CLUSTER
                ),
                default=n_timesteps,
            )
            storage_loss_len = max(n_timesteps, tsam_len)
            storage_level_len = storage_loss_len
        else:
            storage_loss_len = n_timesteps
            storage_level_len = n_timepoints

        for (src, dst), flow in self.flows.items():
            src_label = _format_label(src)
            dst_label = _format_label(dst)
            flow_name = f"Flow ({src_label!r}, {dst_label!r})"
            for attr in _FLOW_TIMESTEP_ATTRS:
                valid_sequence(
                    getattr(flow, attr, None),
                    n_timesteps,
                    name=f"{flow_name}.{attr}",
                )
            for attr in _FLOW_PERIOD_ATTRS:
                valid_sequence(
                    getattr(flow, attr, None),
                    n_periods,
                    name=f"{flow_name}.{attr}",
                )
            if getattr(flow, "nonconvex", None) is not None:
                for attr in _NONCONVEX_TIMESTEP_ATTRS:
                    valid_sequence(
                        getattr(flow.nonconvex, attr, None),
                        n_timesteps,
                        name=f"{flow_name}.nonconvex.{attr}",
                    )
            if getattr(flow, "investment", None) is not None:
                for attr in _INVESTMENT_PERIOD_ATTRS:
                    valid_sequence(
                        getattr(flow.investment, attr, None),
                        n_periods,
                        name=f"{flow_name}.investment.{attr}",
                    )

        for node in self.nodes:
            node_name = f"Node {_format_label(node)!r}"
            if getattr(node, "investment", None) is not None:
                for attr in _INVESTMENT_PERIOD_ATTRS:
                    valid_sequence(
                        getattr(node.investment, attr, None),
                        n_periods,
                        name=f"{node_name}.investment.{attr}",
                    )

            for attr in _NODE_SEQUENCE_DICT_ATTRS:
                seq_dict = getattr(node, attr, None)
                if isinstance(seq_dict, SequenceDict):
                    for key, seq in seq_dict.items():
                        key_label = _format_label(key)
                        valid_sequence(
                            seq,
                            n_timesteps,
                            name=f"{node_name}.{attr}[{key_label!r}]",
                        )

            if isinstance(node, GenericStorage):
                for attr in _STORAGE_TIMESTEP_ATTRS:
                    valid_sequence(
                        getattr(node, attr, None),
                        n_timesteps,
                        name=f"{node_name}.{attr}",
                    )
                valid_sequence(
                    node.loss_rate,
                    storage_loss_len,
                    name=f"{node_name}.loss_rate",
                )
                for attr in _STORAGE_LEVEL_ATTRS:
                    valid_sequence(
                        getattr(node, attr, None),
                        storage_level_len,
                        name=f"{node_name}.{attr}",
                    )
                for attr in _STORAGE_PERIOD_ATTRS:
                    valid_sequence(
                        getattr(node, attr, None),
                        n_periods,
                        name=f"{node_name}.{attr}",
                    )
            elif isinstance(node, GenericCHP):
                valid_sequence(
                    node.beta, n_timesteps, name=f"{node_name}.beta"
                )
                for flow_group, keys in _GENERIC_CHP_CUSTOM_PROPS:
                    flows_dict = getattr(node, flow_group, None) or {}
                    for chp_flow in flows_dict.values():
                        props = getattr(chp_flow, "custom_properties", None)
                        if not isinstance(props, dict):
                            continue
                        for key in keys:
                            val = props.get(key)
                            if isinstance(val, Iterable) and not isinstance(
                                val, (str, bytes)
                            ):
                                valid_sequence(
                                    val,
                                    n_timesteps,
                                    name=f"{node_name}.{flow_group}[{key!r}]",
                                )

    def _add_parent_block_variables(self):
        """Add the parent block variables, which is the `flow` variable,
        indexed by FLOWS and TIMEINDEX."""
        self.flow = po.Var(self.FLOWS, self.TIMESTEPS, within=po.Reals)

        for o, i in self.FLOWS:
            if self.flows[o, i].nominal_capacity is not None:
                if self.flows[o, i].fix is not None:
                    for p, timesteps in self.TIMESTEPS_IN_PERIOD.items():
                        for t in timesteps:
                            self.flow[o, i, t].value = (
                                self.flows[o, i].fix[t]
                                * self.flows[o, i].nominal_capacity[p]
                            )
                            self.flow[o, i, t].fix()
                else:
                    for p, timesteps in self.TIMESTEPS_IN_PERIOD.items():
                        for t in timesteps:
                            self.flow[o, i, t].setub(
                                self.flows[o, i].maximum[t]
                                * self.flows[o, i].nominal_capacity[p]
                            )
                    if not self.flows[o, i].nonconvex:
                        for p, timesteps in self.TIMESTEPS_IN_PERIOD.items():
                            for t in timesteps:
                                self.flow[o, i, t].setlb(
                                    self.flows[o, i].minimum[t]
                                    * self.flows[o, i].nominal_capacity[p]
                                )
                    elif (o, i) in self.UNIDIRECTIONAL_FLOWS:
                        for p, timesteps in self.TIMESTEPS_IN_PERIOD.items():
                            for t in timesteps:
                                self.flow[o, i, t].setlb(0)
            else:
                if (o, i) in self.UNIDIRECTIONAL_FLOWS:
                    for p, timesteps in self.TIMESTEPS_IN_PERIOD.items():
                        for t in timesteps:
                            self.flow[o, i, t].setlb(0)

    def _add_child_blocks(self):
        """Method to add the defined child blocks for components that have
        been grouped in the defined constraint groups. This collects all the
        constraints from the buses, components and flows blocks
        and adds them to the model.
        """
        for group in self._constraint_groups:
            block = group()
            self.add_component(str(block), block)

            # create constraints etc. related with block for all nodes
            # in the group
            block._create(group=self.es.groups.get(group))

    def _add_objective(self, sense=po.minimize, update=False):
        """Method to sum up all objective expressions from the child blocks
        that have been created. This method looks for `_objective_expression`
        attribute in the block definition and will call this method to add
        their return value to the objective function.
        """
        if update:
            self.del_component("objective")

        expr = 0

        for block in self.component_data_objects():
            if hasattr(block, "_objective_expression"):
                expr += block._objective_expression()

        self.objective = po.Objective(sense=sense, expr=expr)

    def receive_duals(self):
        warnings.warn(
            "Model.receive_duals() is deprecated. Use "
            "Model.solve(duals=True) instead.",
            FutureWarning,
        )
        self._receive_duals()

    def _receive_duals(self):
        """Method sets solver suffix to extract information about dual
        variables from solver. Shadow prices (duals) and reduced costs (rc) are
        set as attributes of the model.
        """
        # Pyomo warns when setting attributes that already exist,
        # so we need to delete them first.
        if self.dual is None:
            del self.dual
        self.dual = po.Suffix(direction=po.Suffix.IMPORT)

        # Pyomo warns when setting attributes that already exist,
        # so we need to delete them first.
        if self.rc is None:
            del self.rc
        self.rc = po.Suffix(direction=po.Suffix.IMPORT)

    def results(self):
        """Returns a nested dictionary of the results of this optimization.
        See the processing module for more information on results extraction.
        """
        warnings.warn(
            "Model.results() is deprecated."
            + " Please use results returned by Model.solve().",
            FutureWarning,
        )
        return processing.results(self)

    def _solve_highs(self, solver, cmdline_options=None, solve_kwargs=None):
        opt = appsi.solvers.Highs()
        opt.config.load_solution = False

        if solve_kwargs.get("tee"):
            opt.config.stream_solver = True

        opt.highs_options = cmdline_options

        self.solver_return = opt.solve(self)
        tc = self.solver_return.termination_condition

        optimal = tc == appsi.base.TerminationCondition.optimal

        if optimal or self.solver_return.best_feasible_objective is not None:
            self.solver_return.solution_loader.load_vars()
        if self.dual is not None:
            try:
                duals = opt.get_duals()
                for c, v in duals.items():
                    self.dual[c] = v
            except RuntimeError:
                warnings.warn(
                    "Could not extract dual variables from HiGHS. This "
                    "typically happens for MIP models, where duals are not "
                    "well-defined.",
                    UserWarning,
                )

        if self.rc is not None:
            try:
                reduced_costs = opt.get_reduced_costs()
                for v_, val in reduced_costs.items():
                    self.rc[v_] = val
            except RuntimeError:
                warnings.warn(
                    "Could not extract reduced costs from HiGHS. This "
                    "typically happens for MIP models, where reduced costs "
                    "are not well-defined.",
                    UserWarning,
                )

        bfo = self.solver_return.best_feasible_objective
        bob = self.solver_return.best_objective_bound
        if bfo not in (None, 0) and bob is not None:
            gap = abs(bfo - bob) / abs(bfo)
        else:
            gap = None

        return SolverResults(
            objective=bfo,
            solver=solver,
            optimal=optimal,
            termination_condition=tc.name,
            status=tc.value,
            wallclock_time=self.solver_return.wallclock_time,
            best_objective_bound=bob,
            best_feasible_objective=bfo,
            gap=gap,
            message=f"Problem solved using '{solver}' with appsi-API of Pyomo",
        )

    def _solve_factory(self, solver, solver_io, solve_kwargs, cmdline_options):
        opt = SolverFactory(solver, solver_io=solver_io)

        # set command line options
        options = opt.options
        for k in cmdline_options:
            options[k] = cmdline_options[k]

        solve_kwargs = dict(solve_kwargs)
        solve_kwargs["suffixes"] = ["dual", "rc"]

        self.solver_return = opt.solve(self, **solve_kwargs)

        status = self.solver_return.Solver.Status
        tc = self.solver_return.Solver.Termination_condition
        msg = getattr(self.solver_return.Solver, "Message", None)
        wt = getattr(self.solver_return.Solver, "Time", None)
        bfo = getattr(self.solver_return.Problem[0], "Upper_bound", None)
        bob = getattr(self.solver_return.Problem[0], "Lower_bound", None)
        if bfo not in (None, 0) and bob is not None:
            gap = abs(bfo - bob) / abs(bfo)
        else:
            gap = None
        try:
            objective = po.value(self.objective)
        except ValueError:
            objective = None

        return SolverResults(
            optimal=status == "ok" and tc == "optimal",
            solver=solver,
            objective=objective,
            termination_condition=tc.name,
            status=status.name,
            wallclock_time=wt,
            best_feasible_objective=bfo,
            best_objective_bound=bob,
            gap=gap,
            message=msg,
        )

    def solve(
        self,
        solver="cbc",
        solver_io="lp",
        allow_nonoptimal=False,
        duals=False,
        solve_kwargs=None,
        cmdline_options=None,
    ):
        r"""Takes care of communication with solver to solve the model.

        Parameters
        ----------
        solver : string
            solver to be used e.g. "cbc", "glpk", "gurobi", "cplex"
        solver_io : string
            pyomo solver interface file format: "lp", "python", "nl", etc.
        allow_nonoptimal : bool
            False: If no optimal solution is found, an error will be risen.
            True: If no optimal solution is found, there will be a warning.
            This is an option for experts. There will be no results in case
            no optimum is found.
        duals : bool
            Receive dual variables and reduced cost.
        solve_kwargs : dict
            Other arguments for the pyomo.opt.SolverFactory.solve() method
            Example : {"tee":True}
        cmdline_options : dict
            Dictionary with command line options for solver e.g.
            {"mipgap":"0.01"} results in "--mipgap 0.01"
            \{"interior":" "} results in "--interior"
            \Gurobi solver takes numeric parameter values such as
            {"method": 2}
        """
        if solve_kwargs is None:
            solve_kwargs = {}
        if cmdline_options is None:
            cmdline_options = {}
        if duals:
            self._receive_duals()

        if solver == "highs":
            solver_info = self._solve_highs(
                solve_kwargs=solve_kwargs,
                cmdline_options=cmdline_options,
                solver=solver,
            )
        else:
            solver_info = self._solve_factory(
                solver=solver,
                solver_io=solver_io,
                solve_kwargs=solve_kwargs,
                cmdline_options=cmdline_options,
            )

        # The solver_results attribute is deprecated and will be removed in
        # future versions To access the original solver return use
        # Model.solver_return
        if solver_info.solver == "highs":
            self._solver_results = self.solver_return.__dict__
        else:
            self._solver_results = self.solver_return

        # --- BEGIN: To be removed for versions >= v0.7 ---
        # EnergySystem.results is not defined in oemof.network but only added
        # at runtime. Thus, we also implement depreciation here.
        self.es._results = self._solver_results

        def results(self):
            warnings.warn(
                "EnergySystem.results is deprecated and will be removed in a"
                " future version. Use solph.Results instead.",
                FutureWarning,
            )
            return self._results

        EnergySystem.results = property(results)
        # --- END ---

        if solver_info.optimal:
            msg = "Optimisation successful."
            logging.info(msg)
        else:
            msg = (
                f"The solver did not return an optimal solution. "
                f"Instead the optimisation ended with\n"
                f"       - status: {solver_info.status}\n"
                f"       - termination condition: "
                f"{solver_info.termination_condition}"
            )

            if allow_nonoptimal:
                warnings.warn(msg, UserWarning)
            else:
                raise RuntimeError(msg)

        # The solver_info is a pandas Series. It is accessible using
        # Results.solver
        return Results(self, solver_info=pd.Series(solver_info.__dict__))

    def relax_problem(self):
        """Relaxes integer variables to reals of optimization model self."""
        po.TransformationFactory("core.relax_integer_vars").apply_to(self)
        return self

    def get_timestep_from_tsam_timestep(self, p, ik, g):
        """Return original timestep from cluster-based timestep"""
        t = (
            p * len(self.TIMESTEPS_IN_PERIOD[p])
            + ik * self.es.tsa_parameters[p]["timesteps"]
            + g
        )
        return t

    def get_cluster_index(self, cluster_type, offset):
        """
        Return cluster index for original or typical periods with or
        without offset
        """
        return [
            (p, k, t)
            for p in range(len(self.es.tsa_parameters))
            for k in range(len(self.es.tsa_parameters[p][cluster_type]))
            for t in range(self.es.tsa_parameters[p]["timesteps"] + offset)
        ]
