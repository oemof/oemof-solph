# -*- coding: utf-8 -*-

# SPDX-FileCopyrightText: oemof e.V. and contributors

"""
General description
-------------------
Use ``constraints.emission_limit`` to cap total CO2 emissions across three
one-hour time steps. Set ``emission_factor`` on the electricity supplied
by the biomass plant and on the fuel supplied to the gas plant. Counting
the gas input includes the fuel needed to cover conversion losses.

Demand is fixed at 20, 40 and 80 MW. Biomass supplies 10, 20 and 30 MW,
or 60 MWh in total. The gas plant must generate the remaining 80 MWh of
electricity. At 58 % efficiency it needs ``80 / 0.58`` MWh of gas.

After solving, ``model.integral_limit_emission_factor()`` gives the total
emissions. With the example factors, this is
``60 * 0.01 + (80 / 0.58) * 0.2``, or about 28.19. The limit of 100
leaves room to spare. Setting ``limit=28`` makes the model infeasible
because both demand and biomass output are fixed.

Code
----
Download source code: :download:`emission_constraint.py </../examples/emission_constraint/emission_constraint.py>`

.. dropdown:: Click to display code

    .. literalinclude:: /../examples/emission_constraint/emission_constraint.py
        :language: python
        :lines: 48-

Installation requirements
-------------------------

This example requires oemof.solph (at least v0.6.4), Matplotlib and the
CBC solver. To install CBC with oemof.solph, use the ``solver`` extra
available from v0.6.6 onwards.

.. code:: bash

    python -m pip install "oemof.solph[solver]>=0.6.6" matplotlib

SPDX-License-Identifier: MIT

"""

import matplotlib.pyplot as plt
import pandas as pd

from oemof import solph
from oemof.solph import constraints


def main(optimize=True, solver="cbc"):
    # create energy system
    energysystem = solph.EnergySystem(
        timeindex=pd.date_range("1/1/2012", periods=3, freq="h"),
        infer_last_interval=True,
    )

    # create gas bus
    bgas = solph.Bus(label="gas")

    # create electricity bus
    bel = solph.Bus(label="electricity")

    # adding the buses to the energy system
    energysystem.add(bel, bgas)

    # create fixed source object representing biomass plants
    energysystem.add(
        solph.components.Source(
            label="biomass",
            outputs={
                bel: solph.Flow(
                    nominal_capacity=100,
                    variable_costs=10,
                    fix=[0.1, 0.2, 0.3],
                    custom_properties={"emission_factor": 0.01},
                )
            },
        )
    )

    # create source object representing the gas commodity
    energysystem.add(
        solph.components.Source(
            label="gas-source",
            outputs={
                bgas: solph.Flow(
                    variable_costs=10,
                    custom_properties={"emission_factor": 0.2},
                )
            },
        )
    )

    energysystem.add(
        solph.components.Sink(
            label="demand",
            inputs={
                bel: solph.Flow(
                    nominal_capacity=200,
                    variable_costs=10,
                    fix=[0.1, 0.2, 0.4],
                )
            },
        )
    )

    # create simple converter object representing a gas power plant
    energysystem.add(
        solph.components.Converter(
            label="pp_gas",
            inputs={bgas: solph.Flow()},
            outputs={bel: solph.Flow(nominal_capacity=200)},
            conversion_factors={bel: 0.58},
        )
    )

    if optimize is False:
        return energysystem

    # initialise the operational model
    model = solph.Model(energysystem)

    # add the emission constraint
    constraints.emission_limit(model, limit=100)

    # print out the emission constraint
    model.integral_limit_emission_factor_upper_limit.pprint()
    model.integral_limit_emission_factor.pprint()

    # solve the model
    results = model.solve()

    # print out the amount of emissions from the emission constraint
    print(model.integral_limit_emission_factor())

    data = results["flow"]
    outflows = data.xs("electricity", axis=1, level=0, drop_level=False)
    inflows = data.xs("electricity", axis=1, level=1, drop_level=False)

    fig = plt.figure()
    ax = fig.add_subplot()

    ax.stackplot(
        inflows.index,
        inflows.T,
        labels=[f"supply: {col[0]}" for col in inflows.columns],
    )
    ax.plot(outflows, "k--", label="demand")

    ax.legend()

    ax.set_xlabel("Time (h)")
    ax.set_ylabel("P (MW)")
    plt.show()


if __name__ == "__main__":
    main()
