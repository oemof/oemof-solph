# -*- coding: utf-8 -*-

"""Modules for providing a convenient data structure for solph results.

SPDX-FileCopyrightText: Stephan Günther
SPDX-FileCopyrightText: Patrik Schönfeldt <patrik.schoenfeldt@dlr.de>
SPDX-FileCopyrightText: Eva Schischke

SPDX-License-Identifier: MIT

"""

import warnings
from collections.abc import Hashable
from itertools import groupby
from typing import Any

import pandas as pd
from oemof.tools.debugging import ExperimentalFeatureWarning
from pyomo.core.base.var import Var
from pyomo.environ import ConcreteModel
from pyomo.opt.results.container import ListContainer

import oemof.solph


class Results:
    """provides functionality for results processing

    Takes pyomo results and uses keys to access different types of results.
    Some of these keys are related to meta_results of the solver,
    and some of the variables are related to the oemof.solph model.
    Examples are 'flow', 'storage_content', and 'invest'.

    Example
    -------
    >>> from oemof import solph
    >>> energysystem = solph.EnergySystem(timeindex=[1,2,3])
    >>> energysystem_model = solph.Model(energysystem)
    >>> results = energysystem_model.solve()
    >>> results.get("flow")  # with the equivalent `results["flow"]`
    """

    def __init__(self, model: ConcreteModel, solver_info):
        self._meta_results = model._solver_results
        self._variables = {}
        self._model = model
        self.solver = solver_info
        self._backend = getattr(model, "BACKEND", "pyomo")

        if self._backend in ("linopy", "cvxpy"):
            self._init_linopy(model)
            return

        for variable in model.component_objects(Var):
            var_name = variable.getname()
            # name of the variable
            key = var_name.split(".")[-1]
            # where the variable is found in the model
            occurence = variable.parent_block()

            if (
                key not in self._variables and key not in self._meta_results
            ):  # variable found for the first time
                self._variables[key] = {occurence: variable}
            elif (
                key in self._variables
                and occurence not in self._variables[key]
            ):
                # Variable known name found somewhere new in the model.
                # Aligning names is particularly useful when they name
                # the same thing in different Blocks.
                self._variables[key][occurence] = variable
            else:
                # Only left option should be
                # self._variables[key][occurence] == variable.
                # Iterated over the same thing twice.
                # Case for debugging purposes.
                # We should avoid useless iterations.
                pass

        # adds additional keys for the calculation of opex and capex
        # if the keyword eval_economy is True
        # checks if investment optimization is happing to add capex as key
        # TODO: add keyword for multiperiod

        self._economy = {"variable_costs": None}
        self._duals = self._extract_duals() if model.dual is not None else None
        self._rc = (
            self._extract_reduced_costs() if model.rc is not None else None
        )

        if "invest" in self._variables.keys():
            self._economy["investment_costs"] = None

    def _init_linopy(self, model):
        """Results of a :class:`~oemof.solph.LinopyModel`: the model keeps
        the layout of its variables and builds the tables on request."""
        self._variables = {key: None for key in model._result_keys()}
        self._economy = {"variable_costs": None}
        if "invest" in self._variables:
            self._economy["investment_costs"] = None
        self._duals = model._result_duals() if model.dual is not None else None
        self._rc = (
            model._result_reduced_costs() if model.rc is not None else None
        )

    def keys(self):
        """Method returning keys of the result object

        Returns:
            set: keys that can be used to access results
        """
        keys = (
            self._meta_results.keys()
            | self._variables.keys()
            | self._economy.keys()
        )
        if self._duals is not None:
            keys = keys | {"duals"}
        if self._rc is not None:
            keys = keys | {"reduced_costs"}
        return keys

    def get(
        self,
        key: str,
        default: Any = None,
    ) -> pd.DataFrame | pd.Series | None:
        # TODO:
        #   - Figure out why `Results.init_content` is a `pd.Series`.
        #   - Support `Var`s as arguments?
        #   - Add column (level) and index names like:
        #       source, target, timestep etc.
        """Return a `DataFrame` view of the model's `variable`.

            The function signature mimics the function `get` of a `dict`,
            similarly, you can also replace e.g. `results.get("flow")`
            with the equivalent `results["flow"]`.

        Parameters
        ----------
        key : string
            name of a result (e.g. pyomo variable or derived quantity)
        default : Any
            value to return if key is not found

        Returns
        -------
        pd.DataFrame or pd.Series: Result including corresponding time axis
        """

        if key == "variable_costs":
            return self._calc_variable_costs()
        # This can be removed in v0.7 - start
        elif key in ("Problem", "Solution", "Solver"):
            warnings.warn(
                f"The key '{key}' is deprecated,"
                " please use the solver attribute instead "
                "e.g. results.solver.",
                FutureWarning,
            )
            return self._meta_results.get(key)
        # This can be removed in v0.7 - end
        elif key == "investment_costs":
            return self._calc_capex()
        elif key in self._variables and self._backend in ("linopy", "cvxpy"):
            return self._model._result_frame(key)
        elif key in self._variables:
            rv = []
            for occurence in self._variables[key]:
                dataset = self._variables[key][occurence]
                rv.append(
                    pd.DataFrame(dataset.extract_values(), index=[0]).stack(
                        future_stack=True
                    )
                )
            # We assume that varables with the same name
            # also use the same index but have disjunct values on that index.
            # For example, the status of a Flow is depending on the type of
            # Flow is defined in either NonConvexFlowBlock or
            # InvestNonConvexFlowBlock. As this technical detail does not
            # interest users, we concatinate all collected DataFrames.
            # Note that this simplification might lead to unexpected results
            # if third-party code introduces a variable name collision.
            rv = pd.concat(rv, axis=1)

            if not rv.empty:
                # overwrite known indexes
                index_type = tuple(dataset.index_set().subsets())[-1].name
                match index_type:
                    case "TIMEPOINTS":
                        rv.index = self._model.es.timeindex
                    case "TIMESTEPS":
                        rv.index = self._model.es.timeindex[:-1]
                    case _:
                        rv.index = rv.index.get_level_values(-1)
                return rv
        elif key == "duals" and self._duals is not None:
            return self._duals
        elif key == "reduced_costs" and self._rc is not None:
            return self._rc

        return default

    # --- BEGIN: The following code can be removed for versions >= v0.7 ---
    def to_df(self, variable: str) -> pd.DataFrame | pd.Series:
        """Compatibility wrapper for Results.get."""
        warnings.warn(
            "Function name 'Results.to_df(str)' is outdatet,"
            + " use 'Results.get(str)' instead.",
            category=FutureWarning,
        )
        df = self.get(variable)
        if df is None:
            raise KeyError(f"Key '{variable}' not in Results.")
        return df

    #  --- END ---

    @staticmethod
    def _economy_calculation_waring():
        warnings.warn(
            "Economic calculations in results are experimental."
            + " Details such as naming conventions or programming interface"
            + " can change with without notice.",
            category=ExperimentalFeatureWarning,
        )

    @staticmethod
    def _direct_pyomo_result_waring():
        warnings.warn(
            "Direct access to Pyomo results is only provided as a"
            + " compatibility layer and is planed to be removed.",
            category=FutureWarning,
        )

    def _calc_capex(self):
        self._economy_calculation_waring()
        # extract the the optimized investment sizes
        try:
            invest_values = self["invest"]
        except KeyError:  # no investments
            return pd.DataFrame()

        # Initialize an empty dictionary to collect results
        capex_data = {}

        # calculate yearly investment costs associated with investment FLOWS
        # and store data in capex_data dictionary

        # TODO: is it really necessary to loop over all flows again or is it
        # possible to use the flows of 'invest_values'?
        for i, o in self._model.FLOWS:
            # access the costs of each investment flow
            if hasattr(self._model.flows[i, o], "investment"):
                # map investment and costs and multiply
                for col in invest_values.columns:
                    if isinstance(col, oemof.solph.components.GenericStorage):
                        pass
                    else:
                        if col[0] == i and col[1] == o:
                            invest_size = invest_values[col][0]

                            investment_costs = (
                                self._model.flows[i, o].investment.ep_costs[0]
                                * invest_size
                                + self._model.flows[i, o].investment.offset[0]
                            )

                            # Save values to dictionary
                            capex_data[col] = investment_costs

            else:
                pass

        # calculate yearly investment costs associated with GenericStorages
        # and store data in capex_data dictionary
        for node in self._model.nodes:
            if isinstance(
                node,
                oemof.solph.components._generic_storage.GenericStorage,
            ):
                # map investment and costs and mulitply
                for col in invest_values.columns:
                    if isinstance(col, oemof.solph.components.GenericStorage):
                        if col == node:
                            invest_size = invest_values[col][0]

                            investment_costs = (
                                node.investment.ep_costs[0] * invest_size
                                + node.investment.offset[0]
                            )

                            # Save values to dictionary
                            capex_data[col] = investment_costs
                    else:
                        pass

        df_capex = pd.DataFrame([capex_data])

        return df_capex

    def _calc_variable_costs(self):
        self._economy_calculation_waring()
        df_opex = pd.DataFrame()

        # extract the optimized flow values
        try:
            flow_values = self["flow"]
        except KeyError:  # no flows
            return pd.DataFrame()

        for i, o in flow_values.columns:
            # access the variable costs of each flow
            variable_costs = self._model.flows[i, o].variable_costs
            # map flows and variable costs and multiply
            df_opex[(i, o)] = variable_costs * flow_values[(i, o)]

        return df_opex

    # --- BEGIN: The following code can be removed for versions >= v0.7 ---
    @property
    def timeindex(self):
        """Returns timeindex of energy system

        Returns:
            float: time index of the model
        """
        warnings.warn(
            "Results.timeindex will be removed in a future version. Use index"
            + " of results returned by Results.get('variable') instead.",
            FutureWarning,
        )
        return self._model.es.timeindex

    def _extract_suffix_dataframe(
        self, suffix, grouped_components: dict
    ) -> pd.DataFrame | None:
        """Build a `DataFrame` from a pyomo `Suffix` (dual or rc values).

        Parameters
        ----------
        suffix : pyomo.core.base.suffix.Suffix
            The suffix holding the values (`model.dual` or `model.rc`).
        grouped_components : dict
            Mapping of a column key (e.g. bus, or (source, target) tuple)
            to an ordered list of pyomo components (constraints or
            variables), one per timestep, whose suffix value is extracted.

        Returns
        -------
        pd.DataFrame or None
        """
        data = {
            key: [
                suffix.get(component, float("nan")) for component in components
            ]
            for key, components in grouped_components.items()
        }
        df = pd.DataFrame(data)
        if self._model.es.timeindex is not None:
            df.index = self._model.es.timeindex[: len(df)]
        return df

    def _extract_duals(self) -> pd.DataFrame | None:
        """Extract dual variables (shadow prices) of the bus balance
        constraints. Only called if `Model.receive_duals()` was invoked.
        """
        grouped = groupby(
            sorted(self._model.BusBlock.balance.keys()), lambda t: t[0]
        )
        grouped_components = {
            bus: [self._model.BusBlock.balance[bus, t] for _, t in ts]
            for bus, ts in grouped
        }
        return self._extract_suffix_dataframe(
            self._model.dual, grouped_components
        )

    def _extract_reduced_costs(self) -> pd.DataFrame | None:
        """Extract reduced costs of the flow variables. Only called if
        `Model.receive_duals()` was invoked (both `cbc` and `highs`).
        """
        grouped_components = {
            (src, dst): [
                self._model.flow[src, dst, t] for t in self._model.TIMESTEPS
            ]
            for src, dst in self._model.FLOWS
        }
        return self._extract_suffix_dataframe(
            self._model.rc, grouped_components
        )

    def __getitem__(self, key: str) -> pd.DataFrame | ListContainer:
        """
        Allows dictionary like access, as in results['invest']

        Parameters
        ----------
        key : string
            name of a result (e.g. pyomo variable or derived quantity)

        Returns
        -------
        pd.DataFrame, pd.Series, or ListContainer: Result
        """
        # backward-compatibility with returned results object from Pyomo
        rv = self.get(key)
        if rv is None:
            raise KeyError(f"Key '{key}' not in Results.")
        return rv

    def __contains__(self, key: Hashable) -> bool:
        return (
            key in self._meta_results
            or key in self._variables
            or key in self.keys()
        )
