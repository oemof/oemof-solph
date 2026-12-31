.. SPDX-FileCopyrightText: oemof e.V. and contributors
..
.. SPDX-License-Identifier: MIT

.. _district_heating_rolling_horizon_label:

Rolling-horizon dispatch for district heating
~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~~

The :ref:`introductory district-heating tutorial <district_heating_portfolio_optimization_label>`
optimizes the whole year in one solve. This example keeps system capacities
fixed and repeatedly solves a shorter operational forecast. At each run it
applies only the first 24 hours, reads the resulting heat-storage level, and
uses that level to initialize the next run.

The example uses the cold spell from 12 January to 3 February 2019, a 72-hour
forecast horizon, a 24-hour dispatch step, and fixed capacities of 10 MW for
the gas boiler, 5 MW for the heat pump, and 175 MWh for thermal storage. A
high-cost slack source represents unserved heat when those assumptions cannot
cover demand. It is a diagnostic placeholder, not a proposed physical unit.
For this example, the storage's maximum charge and discharge power is set to
its energy capacity divided by 24 hours. This 24-hour nominal duration is a
modeling assumption, not a general physical constraint; real limits depend on
the storage and its heat exchangers.

The input data are treated as perfect forecasts within each 72-hour window.
Replacing those slices with weather and price forecasts is the next step for a
real controller. This keeps the example focused on the difference between
full-year optimization and rolling operation. The storage end level is free in
each window and can be sensitive to horizon length; operational studies should
consider a longer horizon or an explicit terminal-value constraint.

The loop below rebuilds a model for every window. The final storage value after
the applied part is divided by the fixed capacity and becomes the next solve's
``initial_storage_level``.
The model keeps a 10% reserve (``min_storage_level=0.1``), so the initial level
must be between 0.1 and 1.

.. literalinclude:: /../tutorials/advanced/district_heating_rolling_horizon/district_heating_rolling_horizon.py
    :language: python
    :start-after: # [rolling_horizon_start]
    :end-before: # [rolling_horizon_end]

Run the complete script with::

    python tutorials/advanced/district_heating_rolling_horizon/district_heating_rolling_horizon.py

It prints the unserved heat over the selected period and plots the dispatch and
storage trajectory. The chart helps compare the actual storage state and
unserved demand with a full-year perfect-foresight result.
