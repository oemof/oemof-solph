# -*- coding: utf-8 -*-
"""
Example that illustrates how to use custom component
`PiecewiseLinearConverter` can be used.

SPDX-FileCopyrightText: Jann Launer
SPDX-FileCopyrightText: Uwe Krien
SPDX-FileCopyrightText: Patrik Schönfeldt <patrik.schoenfeldt@dlr.de>

SPDX-License-Identifier: MIT
"""

import numpy as np
import pandas as pd

import oemof.solph as solph
from oemof.solph import EnergySystem
from oemof.solph import Model
from oemof.solph.buses import Bus
from oemof.solph.components import Sink
from oemof.solph.flows import Flow


def test_pwlc():
    # Set timeindex and create data
    periods = 20
    datetimeindex = pd.date_range("1/1/2019", periods=periods, freq="h")
    step = 5
    demand = np.arange(0, step * periods, step)

    # Set up EnergySystem, buses and sink
    energysystem = EnergySystem(
        timeindex=datetimeindex, infer_last_interval=True
    )
    b_gas = Bus(label="biogas", balanced=False)
    b_el = Bus(label="electricity")
    demand_el = Sink(
        label="demand",
        inputs={b_el: Flow(nominal_capacity=1, fix=demand)},
    )

    energysystem.add(b_gas, b_el, demand_el)

    # Define conversion function and breakpoints
    def conv_func(x):
        return 0.01 * x**2

    in_breakpoints = np.arange(0, 110, 25)

    # Create and add PiecewiseLinearConverter
    pwlc = solph.components.experimental.PiecewiseLinearConverter(
        label="pwlc",
        inputs={
            b_gas: solph.flows.Flow(nominal_capacity=100, variable_costs=1)
        },
        outputs={b_el: solph.flows.Flow()},
        in_breakpoints=in_breakpoints,
        conversion_function=conv_func,
        pw_repn="CC",
    )

    energysystem.add(pwlc)

    # Create and solve the optimization model
    optimization_model = Model(energysystem)
    results = optimization_model.solve(solver="cbc")
    flow = results["flow"]

    # Test: Compare results with piecewise linearized function
    def linearized_func(func, x_break, x):
        y_break = func(x_break)
        condlist = [
            (x_l <= x) & (x < x_u)
            for x_l, x_u in zip(x_break[:-1], x_break[1:])
        ]
        funclist = []
        for i in range(len(x_break) - 1):
            b = y_break[i]
            a = (
                (y_break[i + 1] - y_break[i])
                * 1
                / (x_break[i + 1] - x_break[i])
            )
            funclist.append(lambda x, b=b, a=a, i=i: b + a * (x - x_break[i]))
        return np.piecewise(x, condlist, funclist)

    production_expected = linearized_func(
        conv_func, in_breakpoints, flow[(b_gas, pwlc)].values
    )
    production_modeled = flow[(pwlc, b_el)].values
    assert np.allclose(production_modeled, production_expected)


def test_pwlc_non_monotonic_conversion_function():
    # The output peaks inside the breakpoint range, at f(50) = 25, while
    # f(0) = f(100) = 0.
    periods = 3
    energysystem = EnergySystem(
        timeindex=pd.date_range("1/1/2019", periods=periods, freq="h"),
        infer_last_interval=True,
    )
    b_gas = Bus(label="biogas", balanced=False)
    b_el = Bus(label="electricity")
    demand = [10, 20, 25]
    pwlc = solph.components.experimental.PiecewiseLinearConverter(
        label="pwlc",
        inputs={
            b_gas: solph.flows.Flow(nominal_capacity=100, variable_costs=1)
        },
        outputs={b_el: solph.flows.Flow()},
        in_breakpoints=[0, 25, 50, 75, 100],
        conversion_function=lambda x: x * (100 - x) / 100,
        pw_repn="CC",
    )
    energysystem.add(
        b_gas,
        b_el,
        Sink(
            label="demand",
            inputs={b_el: Flow(nominal_capacity=1, fix=demand)},
        ),
        pwlc,
    )

    optimization_model = Model(energysystem)
    results = optimization_model.solve(solver="cbc")
    flow = results["flow"]

    assert np.allclose(flow[(pwlc, b_el)].values, demand)
    # The cheapest input lies on the rising side of the function.
    assert np.allclose(flow[(b_gas, pwlc)].values, [40 / 3, 30, 50])
