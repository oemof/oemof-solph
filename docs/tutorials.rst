.. SPDX-FileCopyrightText: oemof e.V. and contributors
..
.. SPDX-License-Identifier: MIT

.. _tutorials_label:

Tutorials
~~~~~~~~~

In this section we will introduce how to create your first simple oemof.solph models. The
subsections are step by step walkthroughs for typical energy system modelling applications.

If you want to learn more about the basic building blocks, you should have a look at the
:ref:`Documentation section <basic_concepts_label>` after the first steps. If
you have any questions please reach out to the
:ref:`oemof community <support_label>`.

.. toctree::
    :maxdepth: 1
    :hidden:

    introductory_tutorials/district_heating_supply.rst
    introductory_tutorials/home_pv_battery_system.rst
    introductory_tutorials/ev_charging.rst
    introductory_tutorials/temporal_aggregation.rst
    advanced/district_heating_rolling_horizon.rst


.. grid:: 2
    :gutter: 1

    .. grid-item-card::  District heating portfolio
        :link: district_heating_portfolio_optimization_label
        :link-type: ref

        .. image:: /_files/tutorial_dhs_2.svg
            :class: only-light

        .. image:: /_files/tutorial_dhs_2_darkmode.svg
            :class: only-dark

    .. grid-item-card::  Home PV and battery
        :link: home_pv_battery_system_label
        :link-type: ref

        .. image:: /_files/tutorial_home-pv/home_pv_graph_5.svg

.. grid:: 2
    :gutter: 1

    .. grid-item-card::  EV charging
        :link: ev_charging_label
        :link-type: ref

        .. image:: /_files/tutorial_ev-charging/ev_charging_graph_4.svg

    .. grid-item-card::  Time indexes
        :link: temporal_aggregation_tutorial_label
        :link-type: ref

        .. image:: /_files/tutorial_temporal-aggregation/non_equidistant.png

    .. grid-item-card:: Rolling-horizon district heating
        :link: district_heating_rolling_horizon_label
        :link-type: ref

        Simulate dispatch with limited forecasts and carry storage state between windows.
