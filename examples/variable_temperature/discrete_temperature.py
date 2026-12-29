# SPDX-FileCopyrightText: Geert Petrin
# SPDX-FileCopyrightText: Patrik Schönfeldt
# SPDX-FileCopyrightText: DLR e.V.
#
# SPDX-License-Identifier: MIT

"""
General description
-------------------

This is a rather advanced example that shows how temepratures can be considered
as discretised variable in optimisation models fo the heat sector.
It complements a publication that can be found at:
https://doi.org/10.20944/preprints202611.2997.v1
Using multiple discrete temperatures is easier and faster than explicitly using
temperatures as variables (see other example).

The convention in this script is to annotate Flow units (kW or m³/h),
storage units have volume (m³) as their unit, which is assumed to be
equivalent to mass.

Code
----
Download source code: :download:`discrete_temperature.py </../examples/variable_temperature/discrete_temperature.py>`

.. dropdown:: Click to display code

    .. literalinclude:: /../examples/variable_temperature/discrete_temperature.py
        :language: python
        :lines: 51-

Data
----
Save both input files in the same directory as the Python script.

* :download:`demands.csv </../examples/variable_temperature/demands.csv>`
  (:download:`source and licence </../examples/variable_temperature/demands.csv.license>`)
* :download:`weather_dwd.csv </../examples/variable_temperature/weather_dwd.csv>`
  (:download:`source and licence </../examples/variable_temperature/weather_dwd.csv.license>`)

Installation requirements
-------------------------
Install oemof.solph, the default HiGHS solver and the packages used for
plotting, time zones and graph export.

.. code:: bash

    python -m pip install "oemof.solph>=0.6.7" highspy matplotlib pydot pytz
"""

import os

import matplotlib.pyplot as plt
import matplotlib.dates as mdates
import networkx as nx
import numpy as np
import pandas as pd
from pytz import timezone

from oemof.solph import Bus
from oemof.solph import EnergySystem
from oemof.solph import Flow
from oemof.solph import Flow
from oemof.solph import Model
from oemof.solph import Results
from oemof.solph.components import Converter
from oemof.solph.components import GenericStorage
from oemof.solph.components import Sink
from oemof.solph.components import Source
from oemof.solph.constraints import shared_limit


def celsius2kelvin(temperature):
    return temperature + 273.15


def kcal2kilowatthours(energy_in_kcal: float) -> float:
    return 0.001162 * energy_in_kcal


def prepare_input_data(
    start_time=None,
    end_time=None,
) -> pd.DataFrame:
    demand_data = pd.read_csv(
        os.path.join(os.path.dirname(__file__), "demands.csv"),
        index_col=0,
        parse_dates=[0],
    )
    weather_data = pd.read_csv(
        os.path.join(os.path.dirname(__file__), "weather_dwd.csv"),
        index_col=0,
        parse_dates=[0],
    )

    demand_data = demand_data.resample("1h").sum()

    if start_time is None:
        start_time = demand_data.index[0]
    if end_time is None:
        end_time = demand_data.index[-1]

    prepared_data = pd.DataFrame(index=weather_data.index)
    prepared_data = prepared_data[start_time:end_time]

    prepared_data["temp_soil (°C)"] = 5  # easier for this example
    prepared_data["temp_air (°C)"] = weather_data["temp_air (°C)"]
    prepared_data["radiation (kW/m2)"] = weather_data["dni"] / 1000
    prepared_data["Warm Water (kW)"] = kcal2kilowatthours(
        30 * demand_data["Warm Water (l)"]
    )  # We assume 10 °C for fresh water and 40 °C for warm water.
    prepared_data["Space Heating (kW)"] = (
        demand_data["Space Heating (Wh)"] / 1e3
    )

    return prepared_data


def plot_heat_flow_stack(ax, flows, heatsource_plot_data):
    baseline = 0
    for _, data, _ in heatsource_plot_data:
        baseline += data

    # draw top to bottom to let zero width fils disappear
    for label, data, color in heatsource_plot_data[::-1]:
        ax.fill_between(
            flows.index,
            baseline - data,
            baseline,
            color=color,
            step="pre",
            label=label,
        )
        baseline -= data


def main():
    START_TIME = "2017-07-04T00:00:00"
    END_TIME = "2017-07-04T23:00:00"

    SOLVER = "highs"  # could also be e.g. "cbc"
    SOLVER_TIME_LIMIT = 300  # seconds

    COLD_STORAGE_VOLUME = 50  # m³
    WARM_STORAGE_VOLUME = 50  # m³

    FRESH_WATER_TEMPERATURE = 10  # °C
    COLD_STORAGE_TEMPERATURE = 10  # °C
    SPACE_HEATING_TEMPERATURE = 30  # °C
    TAP_WATER_TEMPERATURE = 40  # °C

    HEAT_PUMP_NOMINAL_POWER = 200  # kW
    HEAT_PUMP_EFFICIENCY = 0.45
    HEAT_PUMP_OUTLET_TEMPERATURE = 35  # °C

    DOWNHOLE_POWER = 200  # kW
    DOWNHOLE_DESIGN_DELTA = 5  #  °C

    SOLAR_COLLECTOR_EFFICIENCY = 0.988
    HEAT_LOSS_COEFFIANT = 0.0035  # kW/m2/K
    COLLECTOR_AREA = 500  #  m2
    FLOW_PER_HOUR = 2 * 3600  # 2 l/s * 3600 s/h

    # derrived parameters
    POWER_LIMIT_PER_KELVIN = kcal2kilowatthours(
        FLOW_PER_HOUR
    )  # (rho c_p dot{V}) in kW/K
    VIRUTAL_THERMAL_TRANSMITTANCE = (
        POWER_LIMIT_PER_KELVIN
        * (  # U_C x A_C in kW/k
            1
            - np.exp(
                (
                    -HEAT_LOSS_COEFFIANT
                    * COLLECTOR_AREA
                    * SOLAR_COLLECTOR_EFFICIENCY
                )
                / POWER_LIMIT_PER_KELVIN
            )
        )
    )

    input_data = prepare_input_data(start_time=START_TIME, end_time=END_TIME)

    def Q_st_raw(target_temperature: float) -> pd.Series:
        return VIRUTAL_THERMAL_TRANSMITTANCE * (
            input_data["temp_air (°C)"]
            + input_data["radiation (kW/m2)"] / HEAT_LOSS_COEFFIANT
            - target_temperature
        )

    es = EnergySystem(
        timeindex=input_data.index,
        infer_last_interval=True,
    )

    # Electricity
    #############
    bus_el = Bus(label="(b) el")
    input_grid_el = Source(
        label="(in) el",
        outputs={bus_el: Flow(variable_costs=0.30)},
    )
    es.add(bus_el, input_grid_el)

    # Solar power budget
    #
    # This replaces a binary either/or decision (e.g. limit_active_flow_count)
    # by allowing fractional use as long as the total usage does not exceed
    # a combined limit.
    ##########################################################################
    bus_st = Bus(label="(b) st")
    input_solar = Source(
        label="(in) st",
        outputs={bus_st: Flow(nominal_capacity=1)},
    )
    es.add(bus_st, input_solar)

    # Cold solar collector heat (15 °C, before heat pump)
    # We use freezing point (0 °C) as reference point.
    ####################################################################

    bus_heat_cold = Bus(label=f"(b) {COLD_STORAGE_TEMPERATURE}")

    input_sol_cold = Converter(
        label=f"(c) solar {COLD_STORAGE_TEMPERATURE}",
        inputs={bus_st: Flow()},
        outputs={bus_heat_cold: Flow()},
        conversion_factors={
            bus_heat_cold: Q_st_raw(COLD_STORAGE_TEMPERATURE).clip(lower=0),
        },
    )

    COLD_STORAGE_CONVERSION = 1 / kcal2kilowatthours(
        1000 * (COLD_STORAGE_TEMPERATURE)
    )
    storage_cold = GenericStorage(
        label=f"(s) {COLD_STORAGE_TEMPERATURE}",
        nominal_capacity=COLD_STORAGE_VOLUME,
        balanced=True,
        loss_rate=0,
        inputs={bus_heat_cold: Flow()},
        outputs={bus_heat_cold: Flow()},
        inflow_conversion_factor=COLD_STORAGE_CONVERSION,
        outflow_conversion_factor=1 / COLD_STORAGE_CONVERSION,
    )

    es.add(bus_heat_cold, input_sol_cold, storage_cold)

    # As this one cannot feed into the storage, we keep it separate
    bus_gt = Bus(label="(b) gt")
    input_geothermal = Source(
        label="(in) geothermal",
        outputs={bus_gt: Flow(nominal_capacity=DOWNHOLE_POWER)},
    )
    es.add(bus_gt, input_geothermal)

    # Warm heat (25°C, e.g. for space heating)
    # We use fresh water temperature (10 °C) as reference point.
    ############################################################
    bus_heat_sh = Bus(label=f"(b) {SPACE_HEATING_TEMPERATURE}")

    heating_rod = Converter(
        label="(c) rod",
        inputs={bus_el: Flow()},
        outputs={bus_heat_sh: Flow()},
        conversion_factors={bus_heat_sh: 0.99},  #  99% efficiency
    )

    demand_sh = Sink(
        label="(out) sh",
        inputs={
            bus_heat_sh: Flow(
                nominal_capacity=1,
                fix=input_data["Space Heating (kW)"],
            )
        },
    )

    input_sol_sh = Converter(
        label=f"(c) solar {SPACE_HEATING_TEMPERATURE}",
        inputs={bus_st: Flow()},
        outputs={bus_heat_sh: Flow()},
        conversion_factors={
            bus_heat_sh: Q_st_raw(SPACE_HEATING_TEMPERATURE).clip(lower=0),
        },
    )

    WARM_STORAGE_CONVERSION = 1 / kcal2kilowatthours(
        1000 * (SPACE_HEATING_TEMPERATURE - FRESH_WATER_TEMPERATURE)
    )
    storage_sh = GenericStorage(
        label=f"(s) {SPACE_HEATING_TEMPERATURE}",
        nominal_capacity=WARM_STORAGE_VOLUME,
        balanced=True,
        loss_rate=0,
        inputs={bus_heat_sh: Flow()},
        outputs={bus_heat_sh: Flow()},
        inflow_conversion_factor=WARM_STORAGE_CONVERSION,
        outflow_conversion_factor=1 / WARM_STORAGE_CONVERSION,
    )

    es.add(bus_heat_sh, heating_rod, demand_sh, storage_sh, input_sol_sh)

    # Hot heat (35°C, limit of heat pump)
    # We use fresh water temperature (10 °C) as reference point.
    ############################################################
    bus_heat_hp = Bus(label=f"(b) {HEAT_PUMP_OUTLET_TEMPERATURE}")

    HP_MAX_STORAGE_CONVERSION = 1 / kcal2kilowatthours(
        1000 * (HEAT_PUMP_OUTLET_TEMPERATURE - FRESH_WATER_TEMPERATURE)
    )
    # another subvolume of storage_warm
    storage_hp = GenericStorage(
        label=f"(s) {HEAT_PUMP_OUTLET_TEMPERATURE}",
        nominal_capacity=WARM_STORAGE_VOLUME,
        balanced=True,
        loss_rate=0,
        inputs={bus_heat_hp: Flow()},
        outputs={bus_heat_hp: Flow()},
        inflow_conversion_factor=HP_MAX_STORAGE_CONVERSION,
        outflow_conversion_factor=1 / HP_MAX_STORAGE_CONVERSION,
    )

    already_heated_fraction = (
        SPACE_HEATING_TEMPERATURE - FRESH_WATER_TEMPERATURE
    ) / (HEAT_PUMP_OUTLET_TEMPERATURE - FRESH_WATER_TEMPERATURE)
    step_heater_hp = Converter(
        label=f"(c) el_{SPACE_HEATING_TEMPERATURE}_{HEAT_PUMP_OUTLET_TEMPERATURE}",
        inputs={bus_el: Flow(), bus_heat_sh: Flow()},
        outputs={bus_heat_hp: Flow()},
        conversion_factors={
            bus_heat_sh: already_heated_fraction,
            bus_el: (1 - already_heated_fraction) / 0.95,  #  95% efficiency
        },
    )

    input_sol_hp = Converter(
        label=f"(c) solar {HEAT_PUMP_OUTLET_TEMPERATURE}",
        inputs={bus_st: Flow()},
        outputs={bus_heat_hp: Flow()},
        conversion_factors={
            bus_heat_hp: Q_st_raw(HEAT_PUMP_OUTLET_TEMPERATURE).clip(lower=0),
        },
    )

    es.add(bus_heat_hp, storage_hp, step_heater_hp, input_sol_hp)

    # Hot heat (40°C, e.g. for tap water)
    # We use fresh water temperature (10 °C) as reference point.
    ############################################################

    bus_heat_dhw = Bus(label=f"(b) {TAP_WATER_TEMPERATURE}")

    already_heated_fraction = (
        HEAT_PUMP_OUTLET_TEMPERATURE - FRESH_WATER_TEMPERATURE
    ) / (TAP_WATER_TEMPERATURE - FRESH_WATER_TEMPERATURE)
    flow_heater_dhw = Converter(
        label=f"(c) el_{HEAT_PUMP_OUTLET_TEMPERATURE}_{TAP_WATER_TEMPERATURE}",
        inputs={bus_el: Flow(), bus_heat_hp: Flow()},
        outputs={bus_heat_dhw: Flow()},
        conversion_factors={
            bus_heat_hp: already_heated_fraction,
            bus_el: (1 - already_heated_fraction) / 0.95,  #  95% efficiency
        },
    )

    DHW_STORAGE_CONVERSION = 1 / kcal2kilowatthours(
        1000 * (TAP_WATER_TEMPERATURE - FRESH_WATER_TEMPERATURE)
    )
    # other ansubvolume of storage_warm
    storage_dhw = GenericStorage(
        label=f"(s) {TAP_WATER_TEMPERATURE}",
        nominal_capacity=WARM_STORAGE_VOLUME,
        balanced=True,
        loss_rate=0,
        inputs={bus_heat_dhw: Flow()},
        outputs={bus_heat_dhw: Flow()},
        inflow_conversion_factor=DHW_STORAGE_CONVERSION,
        outflow_conversion_factor=1 / DHW_STORAGE_CONVERSION,
    )

    input_sol_dhw = Converter(
        label=f"(c) solar {TAP_WATER_TEMPERATURE}",
        inputs={bus_st: Flow()},
        outputs={bus_heat_dhw: Flow()},
        conversion_factors={
            bus_heat_dhw: Q_st_raw(TAP_WATER_TEMPERATURE).clip(lower=0),
        },
    )

    demand_dhw = Sink(
        label="(out) DHW",
        inputs={
            bus_heat_dhw: Flow(
                nominal_capacity=1,
                fix=input_data["Warm Water (kW)"],
            ),
        },
    )
    es.add(
        bus_heat_dhw, flow_heater_dhw, demand_dhw, storage_dhw, input_sol_dhw
    )

    # heat pump
    #
    # the heat pump consists of multiple converters,
    # one for each operational mode
    ###########

    # We limit the total power by copying all heat output here.
    bus_hp_output = Bus(label="(b) HP_heat")
    sink_hp_output = Sink(
        label="(out) HP_produced",
        inputs={bus_hp_output: Flow(nominal_capacity=HEAT_PUMP_NOMINAL_POWER)},
    )

    heat_pump_el = Bus(
        label="(b) HP_el",
        inputs={bus_el: Flow()},
    )

    cop_gt_sh = HEAT_PUMP_EFFICIENCY / (
        1
        - celsius2kelvin(
            input_data["temp_soil (°C)"] - 0.5 * DOWNHOLE_DESIGN_DELTA
        )
        / celsius2kelvin(SPACE_HEATING_TEMPERATURE)
    )
    hp_gt_sh = Converter(
        label=f"(c) HP_GT_{SPACE_HEATING_TEMPERATURE}",
        inputs={
            heat_pump_el: Flow(),
            bus_gt: Flow(),
        },
        outputs={
            bus_heat_sh: Flow(),
            bus_hp_output: Flow(),
        },
        conversion_factors={
            heat_pump_el: 1 / cop_gt_sh,
            bus_gt: 1 - 1 / cop_gt_sh,
        },
    )

    es.add(bus_hp_output, sink_hp_output, heat_pump_el)

    cop_gt_dhw = HEAT_PUMP_EFFICIENCY / (
        1
        - celsius2kelvin(
            input_data["temp_soil (°C)"] - 0.5 * DOWNHOLE_DESIGN_DELTA
        )
        / celsius2kelvin(HEAT_PUMP_OUTLET_TEMPERATURE)
    )
    hp_gt_dhw = Converter(
        label=f"(c) HP_GT_{HEAT_PUMP_OUTLET_TEMPERATURE}",
        inputs={
            heat_pump_el: Flow(),
            bus_gt: Flow(),
        },
        outputs={
            bus_heat_hp: Flow(),
            bus_hp_output: Flow(),
        },
        conversion_factors={
            heat_pump_el: 1 / cop_gt_dhw,
            bus_gt: 1 - 1 / cop_gt_dhw,
        },
    )

    cop_cold_sh = HEAT_PUMP_EFFICIENCY / (
        1
        - celsius2kelvin(COLD_STORAGE_TEMPERATURE)
        / celsius2kelvin(SPACE_HEATING_TEMPERATURE)
    )
    hp_cold_sh = Converter(
        label=f"(c) HP_{COLD_STORAGE_TEMPERATURE}_{SPACE_HEATING_TEMPERATURE}",
        inputs={
            heat_pump_el: Flow(),
            bus_heat_cold: Flow(),
        },
        outputs={
            bus_heat_sh: Flow(),
            bus_hp_output: Flow(),
        },
        conversion_factors={
            heat_pump_el: 1 / cop_cold_sh,
            bus_heat_cold: 1 - 1 / cop_cold_sh,
        },
    )

    cop_cold_dhw = HEAT_PUMP_EFFICIENCY / (
        1
        - celsius2kelvin(COLD_STORAGE_TEMPERATURE)
        / celsius2kelvin(HEAT_PUMP_OUTLET_TEMPERATURE)
    )
    hp_cold_dhw = Converter(
        label=f"(c) HP_{COLD_STORAGE_TEMPERATURE}_{HEAT_PUMP_OUTLET_TEMPERATURE}",
        inputs={
            heat_pump_el: Flow(),
            bus_heat_cold: Flow(),
        },
        outputs={
            bus_heat_hp: Flow(),
            bus_hp_output: Flow(),
        },
        conversion_factors={
            heat_pump_el: 1 / cop_cold_dhw,
            bus_heat_cold: 1 - 1 / cop_cold_dhw,
        },
    )

    es.add(hp_gt_sh, hp_gt_dhw, hp_cold_sh, hp_cold_dhw)

    nx_graph = es.to_networkx()
    nx.drawing.nx_pydot.write_dot(
        nx_graph,
        os.path.join(
            os.path.dirname(__file__),
            f"discrete_temperature_graph.dot",
        ),
    )

    # Pyomo constraints
    ###################
    model = Model(es)

    shared_limit(
        model=model,
        quantity=model.GenericStorageBlock.storage_content,
        limit_name=f"combined_warm_storage_limit",
        components=[storage_dhw, storage_hp, storage_sh],
        weights=[1, 1],
        lower_limit=0,
        upper_limit=WARM_STORAGE_VOLUME,
    )

    # Optimisation and plotting
    ###########################

    cmdlineoptions = {
        "cbc": {
            "seconds": SOLVER_TIME_LIMIT,
        },
        "highs": {
            "time_limit": SOLVER_TIME_LIMIT,
        },
    }

    model.solve(
        solver=SOLVER,
        solve_kwargs={"tee": True},
        cmdline_options=cmdlineoptions.get(SOLVER, {}),
        allow_nonoptimal=True,
    )

    # Workaround: manual creation because of non-optimal result
    results = Results(model, solver_info=None)

    flows = results["flow"]
    storage_content = results["storage_content"]

    fig, (ax0, ax1, ax2) = plt.subplots(
        3,
        1,
        height_ratios=[2, 1, 1],
        figsize=(7, 2.5),
        layout="tight",
        sharex=True,
    )

    heatsource_plot_data = [
        ("Geotehrmal", flows[(input_geothermal, bus_gt)], "tab:brown"),
        ("Cold Solar", flows[(input_sol_cold, bus_heat_cold)], "tab:blue"),
        (
            f"Solar ({SPACE_HEATING_TEMPERATURE}°C)",
            flows[(input_sol_sh, bus_heat_sh)],
            "tab:purple",
        ),
        (
            f"Solar ({HEAT_PUMP_OUTLET_TEMPERATURE}°C)",
            flows[(input_sol_hp, bus_heat_hp)],
            "tab:red",
        ),
        (
            f"Solar ({TAP_WATER_TEMPERATURE}°C)",
            flows[(input_sol_dhw, bus_heat_dhw)],
            "tab:orange",
        ),
        ("Heat Pump (el.)", flows[(bus_el, heat_pump_el)], "tab:green"),
        ("Heating Rod", flows[(heating_rod, bus_heat_sh)], "tab:cyan"),
        ("Flow Heater", flows[(bus_el, flow_heater_dhw)], "tab:pink"),
    ]

    plot_heat_flow_stack(ax0, flows, heatsource_plot_data)

    ax0.step(
        input_data.index,
        input_data["Space Heating (kW)"] + input_data["Warm Water (kW)"],
        color="k",
        ls="-",
    )
    ax0.step(
        input_data.index,
        input_data["Space Heating (kW)"],
        color="k",
        ls="--",
    )
    ax0.set_ylabel("Heat Flow\n(kW)")

    ax1.fill_between(
        x=storage_content.index,
        y1=0,
        y2=WARM_STORAGE_VOLUME
        - storage_content[f"(s) {SPACE_HEATING_TEMPERATURE}"]
        - storage_content[f"(s) {HEAT_PUMP_OUTLET_TEMPERATURE}"]
        - storage_content[f"(s) {TAP_WATER_TEMPERATURE}"],
        color="tab:blue",
    )
    ax1.fill_between(
        x=storage_content.index,
        y1=WARM_STORAGE_VOLUME
        - storage_content[f"(s) {SPACE_HEATING_TEMPERATURE}"]
        - storage_content[f"(s) {HEAT_PUMP_OUTLET_TEMPERATURE}"]
        - storage_content[f"(s) {TAP_WATER_TEMPERATURE}"],
        y2=WARM_STORAGE_VOLUME
        - storage_content[f"(s) {HEAT_PUMP_OUTLET_TEMPERATURE}"]
        - storage_content[f"(s) {TAP_WATER_TEMPERATURE}"],
        color="tab:purple",
    )
    ax1.fill_between(
        x=storage_content.index,
        y1=WARM_STORAGE_VOLUME
        - storage_content[f"(s) {HEAT_PUMP_OUTLET_TEMPERATURE}"]
        - storage_content[f"(s) {TAP_WATER_TEMPERATURE}"],
        y2=WARM_STORAGE_VOLUME
        - storage_content[f"(s) {TAP_WATER_TEMPERATURE}"],
        color="tab:red",
    )
    ax1.fill_between(
        x=storage_content.index,
        y1=WARM_STORAGE_VOLUME
        - storage_content[f"(s) {TAP_WATER_TEMPERATURE}"],
        y2=WARM_STORAGE_VOLUME,
        color="tab:orange",
    )
    ax1.set_ylim(0, WARM_STORAGE_VOLUME)
    ax1.set_ylabel("Volume\n(m³)")

    ax2.fill_between(
        x=storage_content.index,
        y1=0,
        y2=COLD_STORAGE_VOLUME
        - storage_content[f"(s) {COLD_STORAGE_TEMPERATURE}"],
        color="tab:cyan",
    )
    ax2.fill_between(
        x=storage_content.index,
        y1=COLD_STORAGE_VOLUME
        - storage_content[f"(s) {COLD_STORAGE_TEMPERATURE}"],
        y2=COLD_STORAGE_VOLUME,
        color="tab:blue",
    )
    ax2.set_ylim(0, COLD_STORAGE_VOLUME)
    ax2.set_ylabel("Volume\n(m³)")
    ax2.set_xlim(storage_content.index[0], storage_content.index[-1])

    ax2.xaxis.set_major_formatter(
        mdates.DateFormatter(
            "%b %d",
            tz=timezone("Europe/Berlin"),
        )
    )
    # remove last day tick
    ax2.xaxis.get_major_ticks()[-1].label1.set_visible(False)
    fig.autofmt_xdate(rotation=0, ha="left")

    fig.savefig(
        os.path.join(
            os.path.dirname(__file__),
            f"discrete_temperature_{START_TIME.replace(':','-')}"
            + f"_{END_TIME.replace(':','-')}.eps",
        )
    )

    plt.show()


if __name__ == "__main__":
    main()
