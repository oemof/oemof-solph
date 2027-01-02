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
import math
import warnings
from dataclasses import dataclass
from logging import getLogger
from typing import ClassVar
from typing import Literal

import pandas as pd
from pyomo import environ as po
from pyomo.contrib import appsi
from pyomo.opt import SolverFactory
from pyomo.opt import SolverStatus
from pyomo.opt import TerminationCondition

from oemof.solph import EnergySystem
from oemof.solph import processing
from oemof.solph.buses._bus import BusBlock
from oemof.solph.components._converter import ConverterBlock
from oemof.solph.flows._invest_non_convex_flow_block import (
    InvestNonConvexFlowBlock,
)
from oemof.solph.flows._investment_flow_block import InvestmentFlowBlock
from oemof.solph.flows._non_convex_flow_block import NonConvexFlowBlock
from oemof.solph.flows._simple_flow_block import SimpleFlowBlock

from ._helpers import legacy_solver_results_from_appsi
from ._results import Results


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
        Objective function value of the solution. Represents the optimal value
        only if ``optimal`` is ``True``.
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
    interface : Literal["auto", "appsi", "solverfactory"]
        Pyomo interface to communicate with the solver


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

    _APPSI_SOLVERS: ClassVar[dict] = {
        "cbc": (appsi.solvers.Cbc, "cbc_options"),
        "cplex": (appsi.solvers.Cplex, "cplex_options"),
        "gurobi": (appsi.solvers.Gurobi, "gurobi_options"),
        "highs": (appsi.solvers.Highs, "highs_options"),
        "ipopt": (appsi.solvers.Ipopt, "ipopt_options"),
        "maingo": (appsi.solvers.MAiNGO, "maingo_options"),
        "wntr": (appsi.solvers.Wntr, "wntr_options"),
    }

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
        self.interface = None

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

    def _solve_appsi(
        self,
        solver: str = "cbc",
        solve_kwargs: None | dict = None,
        cmdline_options: None | dict = None,
        **kwargs,
    ) -> SolverResults:
        """Solve the model with a Pyomo APPSI solver.

        Parameters
        ----------
        solver : str
            Name of the solver registered with APPSI. Defaults to "cbc" (not a
            recommendation).
        solve_kwargs : dict (optional)
            Keyword arguments forwarded to the ``appsi`` interface. Controls
            the behavior of pyomos solver interface. See
            ``pyomo.contrib.appsi.base.SolverConfig`` for a list of accepted
            key-value pairs. Additional keywords are supported for backward
            compatibility with pyomos `SolverFactory`.
        cmdline_options : dict (optional)
            Keyword arguments forwarded to the solvers command-line interface
            (solver specific). Controls the behavior of the selected solver.
            E.g. {"mipgap": 0.01} results in "--mipgap 0.01".
        solver_options : str (optional)
            Name of the solver classes attribute that receives
            ``cmdline_options`` (i.e. ``cbc_options`` for solver ``cbc``s
            ``cbc.cbc_options``).


        Returns
        -------
        solver_info: SolverResult
            Returns a ``SolverResults`` object holding information about the
            solution found by the solver. For unfeasible and unbounded models
            the contained information can be erroneous.
        """
        # map legacy SolverFactory kwargs to APPSI config attributes
        KWARG_TO_CONFIG = {
            "tee": "stream_solver",
            "timelimit": "time_limit",
            "load_solutions": "load_solution",
        }

        if solve_kwargs is None:
            solve_kwargs = {}
        if cmdline_options is None:
            cmdline_options = {}

        if solver in self._APPSI_SOLVERS:
            solver_class = self._APPSI_SOLVERS[solver][0]
            solver_options = (
                kwargs.get("solver_options") or self._APPSI_SOLVERS[solver][1]
            )
        else:
            # handle unknown solvers specified by user
            # TODO: If pyomo supports getting the solver_options name directly,
            # the string insertion could be replaced.
            solver_class = getattr(appsi.solvers, solver)
            solver_options = kwargs.get(
                "solver_options", f"{solver.lower()}_options"
            )
        opt = solver_class()

        for k, v in solve_kwargs.items():
            if k in KWARG_TO_CONFIG:
                msg = (
                    f"Keyword argument '{k}' was set in ``Model.solve``s "
                    f"``solve_kwargs`` but is deprecated for the APPSI "
                    f"interface. The APPSI interface uses "
                    f"'{KWARG_TO_CONFIG[k]}' instead."
                )
                warnings.warn(msg, DeprecationWarning)
                setattr(opt.config, KWARG_TO_CONFIG[k], v)
            else:
                setattr(opt.config, k, v)

        # for consistency nonoptimal solutions are handled in solve function
        opt.config.load_solution = False

        # set cmdline_options if dict is non-empty
        if cmdline_options:
            setattr(opt, solver_options, cmdline_options)

        self.solver_return = opt.solve(self)

        tc = self.solver_return.termination_condition
        optimal = tc == appsi.base.TerminationCondition.optimal

        # load result vars only if optimal or feasible solution is found
        if optimal or self.solver_return.best_feasible_objective is not None:
            self.solver_return.solution_loader.load_vars()

        # appsi does not auto-populate self.dual and self.rc
        # TODO: Write test for dual handling for different solvers
        #       They all seem to react differently, especially if a non-optimal
        #       but feasible solution is found.
        if self.dual is not None:
            self.dual.clear()  # could contain values from previous runs
            try:
                duals = opt.get_duals()
                for c, v in duals.items():
                    self.dual[c] = v
            except RuntimeError:
                warnings.warn(
                    f"Could not extract dual variables from {solver}. "
                    "This typically happens for one of the three "
                    "following reasons:\n\t1) The model is a MIP model, "
                    "where duals are not well-defined.\n\t2) The "
                    "specified solver does not support the extraction "
                    "of dual variables values.\n\t3) The solver could "
                    "only find a feasible but non-optimal solution and "
                    "does not support extraction of the dual variables "
                    "values for such solutions.",
                    UserWarning,
                )
        # TODO: Write test for dual handling for different solvers
        #       They all react differently, especially if a non-optimal
        #       but feasible solution is found.
        if self.rc is not None:
            self.rc.clear()  # could contain values from previous runs
            try:
                reduced_costs = opt.get_reduced_costs()
                for var, rc_val in reduced_costs.items():
                    self.rc[var] = rc_val
            except RuntimeError:
                warnings.warn(
                    f"Could not extract reduced costs from {solver}. "
                    "This typically happens for one of the three "
                    "following reasons:\n\t1) The model is a MIP model, "
                    "where reduced costs are not well-defined.\n\t2) The "
                    "specified solver does not support the extraction of "
                    "reduced costs.\n\t3) The solver could only find a "
                    "feasible but non-optimal solution and does not "
                    "support extraction of the reduced costs for such "
                    "solutions.",
                    UserWarning,
                )
        try:
            objective = po.value(self.objective)
        except ValueError:
            objective = None
        msg = getattr(self.solver_return, "Message", None)
        wt = getattr(self.solver_return, "wallclock_time", None)
        bfo = getattr(self.solver_return, "best_feasible_objective", None)
        bob = getattr(self.solver_return, "best_objective_bound", None)
        # Note: appsi sets bob to inf or -inf if solver doesn't return a value.
        if bfo not in (None, 0) and bob is not None:
            gap = abs(bfo - bob) / abs(bfo)
        else:
            gap = None

        return SolverResults(
            optimal=optimal,
            status=tc.value,
            termination_condition=tc.name,
            message=msg,
            wallclock_time=wt,
            objective=objective,
            solver=solver,
            gap=gap,
            best_feasible_objective=bfo,
            best_objective_bound=bob,
        )

    def _solve_factory(
        self,
        solver: str = "cbc",
        solve_kwargs: None | dict = None,
        cmdline_options: None | dict = None,
        **kwargs,
    ) -> SolverResults:
        """Solve the model with Pyomo's ``SolverFactory`` interface.

        Parameters
        ----------
        solver : str
            Name of the solver registered with ``SolverFactory``.
        solve_kwargs : dict
            Keyword arguments forwarded to the ``solve`` method of
            ``SolverFactory``. Controls the behavior of pyomos
            ``SolverFactory``. See ``pyomo.opt.base.solvers.OptSolver._presolve
            for a list of supported key-value pairs.
        cmdline_options : dict
            Keyword arguments forwarded to the solvers command-line interface
            (solver specific).Controls the behavior of the selected solver.
            E.g. {"mipgap":0.01} results in "--mipgap 0.01".
        solver_io : str (optional)
            Solver interface or file format passed to ``SolverFactory``.
            Defaults to "lp".

        Returns
        -------
        solver_info: SolverResult
            Returns a ``SolverResults`` object holding information about the
            solution found by the solver. For unfeasible and unbounded models
            the contained information can be erroneous.
        """
        if solve_kwargs is None:
            solve_kwargs = {}
        if cmdline_options is None:
            cmdline_options = {}
        solver_io = kwargs.get("solver_io") or "lp"

        opt = SolverFactory(solver, solver_io=solver_io)

        # set command line options
        options = opt.options
        for k in cmdline_options:
            options[k] = cmdline_options[k]

        # pyomo suffixes must be set for duals or rc extraction from solver
        # TODO: write test for suffix setting and self.dual / self.rc bhvr
        if "suffixes" in solve_kwargs and not isinstance(
            solve_kwargs["suffixes"], list
        ):
            msg = "'solve_kwargs['suffixes']' must be of type 'list'."
            raise ValueError(msg)
        elif "suffixes" not in solve_kwargs:
            solve_kwargs["suffixes"] = []

        if self.dual is not None:
            solve_kwargs["suffixes"].append("dual")

        if self.rc is not None:
            solve_kwargs["suffixes"].append("rc")

        self.solver_return = opt.solve(self, **solve_kwargs)

        status = self.solver_return.Solver.Status
        tc = self.solver_return.Solver.Termination_condition
        optimal = (
            status == SolverStatus.ok and tc == TerminationCondition.optimal
        )
        is_mip = any(
            v.is_integer() or v.is_binary()
            for v in self.component_data_objects(po.Var, active=True)
        )
        msg = getattr(self.solver_return.Solver, "Message", None)
        wt = getattr(self.solver_return.Solver, "Time", None)
        bfo = getattr(self.solver_return.Problem[0], "Upper_bound", None)
        bob = getattr(self.solver_return.Problem[0], "Lower_bound", None)
        # appsi sets bob to inf or -inf if the solver does not report a value
        if (
            optimal
            and not is_mip  # MIP report 'optimal' if allowed mipgap is reached
            and bfo is not None
            and math.isfinite(bfo)
            and bob is not None
            and not math.isfinite(bob)
        ):
            bob = bfo  # replicates SolverFactory behavior
            self.solver_return.best_objective_bound = bob
        if bfo not in (None, 0) and bob is not None:
            gap = abs(bfo - bob) / abs(bfo)
        else:
            gap = None
        try:
            objective = po.value(self.objective)
        except ValueError:
            objective = None

        return SolverResults(
            optimal=optimal,
            status=str(status),
            termination_condition=str(tc),
            message=msg,
            wallclock_time=wt,
            objective=objective,
            solver=solver,
            best_feasible_objective=bfo,
            best_objective_bound=bob,
            gap=gap,
        )

    def _set_solver_interface(
        self, solver: str, interface: Literal["auto", "appsi", "solverfactory"]
    ) -> None:
        """
        Set the correct solver interface (``appsi`` or ``SolverFactory``) based
        on ``solver`` and ``interface`` selection.

        Parameters
        ----------
        solver : str
            The name of the solver.
        interface : str
            The name of the interface. Can be one of "auto", "appsi" or
            "solverfactory".
        """
        if interface == "auto":
            if solver in self._APPSI_SOLVERS:
                self.interface = "appsi"
                msg = (
                    f"Solver interface 'appsi' selected by default for "
                    f"solver '{solver}'."
                )
            else:
                self.interface = "solverfactory"
                msg = (
                    "Solver interface 'appsi' is not supported for solver "
                    f"'{solver}'. Using pyomos 'SolverFactory' as fallback."
                )
            logging.info(msg)

        elif interface == "appsi":
            if solver not in self._APPSI_SOLVERS:
                msg = (
                    f"Solver '{solver}' is not officially supported by 'appsi'"
                    f" interface. A generic implementation is tested. If this"
                    f" fails, set the interface to 'auto'/'solverfactory', or"
                    f" use a different solver."
                )
                warnings.warn(msg, UserWarning)
            self.interface = "appsi"
        elif interface == "solverfactory":
            # simplifies depreciation of solver factory later on this way
            self.interface = "solverfactory"
        else:
            msg = (
                f"Solver interface '{interface}' is not supported. "
                f"Please use one of 'appsi', 'solverfactory' or 'auto'."
            )
            raise ValueError(msg)

    def solve(
        self,
        solver: str = "cbc",
        interface: Literal["auto", "appsi", "solverfactory"] = "auto",
        allow_nonoptimal: bool = False,
        duals: bool = False,
        solve_kwargs: None | dict = None,
        cmdline_options: None | dict = None,
        solver_io: str | None = None,
        solver_options: str | None = None,
    ) -> Results | dict:
        r"""Takes care of communication with solver to solve the model.

        Parameters
        ----------
        solver : string
            solver to be used e.g. "cbc", "glpk", "gurobi", "cplex".
            Defaults to "cbc" (not a recommendation).
        interface : Literal["auto", "appsi", "solverfactory"]
            interface to use between pyomo and the solver ("auto",
            "solverfactory", "appsi").
        allow_nonoptimal : bool
            False: Raises error if no optimal solution is found.
            True: Raises warning if no optimal solution is found.
            This is an option for experts. There will be no results in case
            no optimum is found.
        duals : bool
            Receive dual variables and reduced cost.
        solve_kwargs : dict
            Additional arguments for the solver's ``solve`` method, e.g.
            ``{"tee": True}``. APPSI solvers currently use ``tee`` to enable
            solver output; other arguments are forwarded by the
            ``SolverFactory`` path.
        cmdline_options : dict
            Solver-specific options. APPSI solvers receive these through
            their options attribute; ``SolverFactory`` solvers receive them
            through their ``options`` mapping. For example,
            ``{"mipgap": 0.01}`` sets a MIP gap, while Gurobi accepts numeric
            parameters such as ``{"method": 2}``.
        solver_io : string
            File format for communication between pyomo and selected solver (
            "lp", "python", "nl", etc.). Only relevant if `interface` is
            `solverfactory` or `auto` with a solver that defaults to pyomos
            `SolverFactory`. Defaults to "lp".
        solver_options : str
            Name of the solver attribute that receives ``cmdline_options`` (
            e.g. "cbc_options" for solver `cbc`).
            Only relevant if pyomos `appsi` interface is used.

        Returns
        -------
        Results or dict
            An optimal solve returns a ``SolverResults`` object. If
            ``allow_nonoptimal=True`` and the solver is non-optimal, a warning
            is issued and the solvers metadata is returned instead.

        Raises
        ------
        RuntimeError
            If the solver does not return an optimal solution and
            ``allow_nonoptimal`` is false.
        """
        if solve_kwargs is None:
            solve_kwargs = {}
        if cmdline_options is None:
            cmdline_options = {}
        if duals:
            self._receive_duals()

        self._set_solver_interface(solver=solver, interface=interface)

        if self.interface == "appsi":
            solver_info = self._solve_appsi(
                solver=solver,
                solve_kwargs=solve_kwargs,
                cmdline_options=cmdline_options,
                solver_io=solver_io,
                solver_options=solver_options,
            )
        else:
            solver_info = self._solve_factory(
                solver=solver,
                solve_kwargs=solve_kwargs,
                cmdline_options=cmdline_options,
                solver_io=solver_io,
                solver_options=solver_options,
            )

        # TODO: Move this into previous if/else
        if self.interface == "appsi":
            self._solver_results = legacy_solver_results_from_appsi(
                self.solver_return
            )
        else:
            self._solver_results = self.solver_return

        # --- BEGIN: To be removed for versions >= v0.7 ---
        # EnergySystem.results is not defined in oemof.network but only added
        # at runtime. Thus, we also implement deprecation here.
        self.es._results = self._solver_results

        def results(self):
            warnings.warn(
                "EnergySystem.results is deprecated and will be removed in a"
                " future version. Use solph.Results instead.",
                FutureWarning,
            )
            return self._results

        # Only add the property if it hasn't been added already
        # (to avoid issues with multiple solve() calls)
        if not isinstance(getattr(EnergySystem, "results", None), property):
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
        # TODO: make this differentiate between 'appsi' and 'solverfactory'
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
