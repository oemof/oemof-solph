# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

"""Dispatch a district-heating system with a rolling forecast horizon.

The capacities are fixed for this operational example. The forecast window
uses the input time series directly, so it is perfect within the selected
horizon; a real controller would pass its demand and price forecasts instead.
"""

from math import isclose
from pathlib import Path

import matplotlib.pyplot as plt
import pandas as pd

from oemof import solph

GAS_BOILER = "gas boiler"
HEAT_PUMP = "heat pump"
HEAT_STORAGE = "heat storage"
UNSERVED_HEAT = "unserved heat"
HEAT_BUS = "heat network"
GAS_BUS = "gas network"
WASTE_HEAT_BUS = "waste heat network"
ELECTRICITY_BUS = "electricity network"
MIN_STORAGE_LEVEL = 0.1
STORAGE_LEVEL_BOUND_TOLERANCE = 1e-12


def solve_window(
    data,
    initial_storage_level,
    demand_capacity,
    gas_boiler_capacity,
    heat_pump_capacity,
    storage_capacity,
    solver,
):
    """Build and solve one dispatch window with a fixed starting storage SOC."""
    if not isinstance(data.index, pd.DatetimeIndex):
        raise TypeError("data must have an hourly DatetimeIndex")
    expected_index = pd.date_range(
        start=data.index[0], periods=len(data.index), freq="h"
    )
    if not data.index.equals(expected_index):
        raise ValueError("data must have consecutive hourly timestamps")

    # CSV parsing drops pandas' frequency metadata. Supplying the frequency
    # explicitly also keeps short final windows from trying to infer it.
    system = solph.EnergySystem(
        timeindex=expected_index, infer_last_interval=True
    )
    heat_bus = solph.Bus(label=HEAT_BUS)
    gas_bus = solph.Bus(label=GAS_BUS)
    waste_heat_bus = solph.Bus(label=WASTE_HEAT_BUS)
    electricity_bus = solph.Bus(label=ELECTRICITY_BUS)
    system.add(heat_bus, gas_bus, waste_heat_bus, electricity_bus)

    system.add(
        solph.components.Source(
            label="gas source",
            outputs={gas_bus: solph.Flow(variable_costs=data["gas price"])},
        ),
        solph.components.Source(
            label="electricity source",
            outputs={
                electricity_bus: solph.Flow(
                    variable_costs=data["el_spot_price"]
                )
            },
        ),
        solph.components.Source(
            label="waste heat source",
            outputs={waste_heat_bus: solph.Flow()},
        ),
        solph.components.Source(
            label=UNSERVED_HEAT,
            outputs={heat_bus: solph.Flow(variable_costs=10_000)},
        ),
        solph.components.Sink(
            label="heat demand",
            inputs={
                heat_bus: solph.Flow(
                    nominal_capacity=demand_capacity,
                    fix=data["heat demand"] / demand_capacity,
                )
            },
        ),
    )

    system.add(
        solph.components.Converter(
            label=GAS_BOILER,
            inputs={gas_bus: solph.Flow()},
            outputs={
                heat_bus: solph.Flow(
                    nominal_capacity=gas_boiler_capacity,
                    variable_costs=1.10,
                )
            },
            conversion_factors={heat_bus: 0.95},
        ),
        solph.components.Converter(
            label=HEAT_PUMP,
            inputs={
                electricity_bus: solph.Flow(),
                waste_heat_bus: solph.Flow(),
            },
            outputs={
                heat_bus: solph.Flow(
                    nominal_capacity=heat_pump_capacity,
                    variable_costs=1.2,
                )
            },
            conversion_factors={
                electricity_bus: 1 / 3.5,
                waste_heat_bus: 2.5 / 3.5,
            },
        ),
        solph.components.GenericStorage(
            label=HEAT_STORAGE,
            nominal_capacity=storage_capacity,
            initial_storage_level=initial_storage_level,
            balanced=False,
            inputs={
                heat_bus: solph.Flow(
                    nominal_capacity=storage_capacity / 24,
                    variable_costs=0.1,
                )
            },
            outputs={
                heat_bus: solph.Flow(
                    nominal_capacity=storage_capacity / 24,
                    variable_costs=0.1,
                )
            },
            loss_rate=0.001,
            min_storage_level=MIN_STORAGE_LEVEL,
        ),
    )

    model = solph.Model(system)
    return model.solve(solver=solver)


def _normalize_storage_level(storage_level):
    """Snap solver roundoff at storage bounds back to the exact bound."""
    if storage_level < MIN_STORAGE_LEVEL and isclose(
        storage_level,
        MIN_STORAGE_LEVEL,
        rel_tol=0.0,
        abs_tol=STORAGE_LEVEL_BOUND_TOLERANCE,
    ):
        return MIN_STORAGE_LEVEL
    if storage_level > 1.0 and isclose(
        storage_level,
        1.0,
        rel_tol=0.0,
        abs_tol=STORAGE_LEVEL_BOUND_TOLERANCE,
    ):
        return 1.0
    return storage_level


def run_rolling_horizon(
    data,
    horizon_hours=72,
    step_hours=24,
    initial_storage_level=0.5,
    gas_boiler_capacity=10.0,
    heat_pump_capacity=5.0,
    storage_capacity=175.0,
    solver="highs",
):
    """Run dispatch, applying only the first ``step_hours`` of each solve.

    The storage content after the applied part of a window becomes the initial
    level of the next solve. The 10% storage reserve means the initial level
    must be between 0.1 and 1. ``data`` must contain hourly heat demand, gas
    price, and electricity spot price columns.
    """
    if data.empty:
        raise ValueError("data must contain at least one time step")
    if horizon_hours <= 0 or step_hours <= 0:
        raise ValueError("horizon_hours and step_hours must be positive")
    if step_hours > horizon_hours:
        raise ValueError("step_hours cannot exceed horizon_hours")
    if not MIN_STORAGE_LEVEL <= initial_storage_level <= 1:
        raise ValueError(
            f"initial_storage_level must be between {MIN_STORAGE_LEVEL} and 1"
        )
    if (
        storage_capacity <= 0
        or gas_boiler_capacity <= 0
        or heat_pump_capacity <= 0
    ):
        raise ValueError("all capacities must be positive")
    required_columns = {"heat demand", "gas price", "el_spot_price"}
    missing_columns = required_columns.difference(data.columns)
    if missing_columns:
        raise ValueError(f"data is missing columns: {sorted(missing_columns)}")

    demand_capacity = float(data["heat demand"].max())
    if demand_capacity <= 0:
        raise ValueError("heat demand must have a positive maximum")

    # [rolling_horizon_start]
    applied_windows = []
    for start in range(0, len(data), step_hours):
        forecast = data.iloc[start : start + horizon_hours]
        results = solve_window(
            forecast,
            initial_storage_level,
            demand_capacity,
            gas_boiler_capacity,
            heat_pump_capacity,
            storage_capacity,
            solver,
        )
        applied_steps = min(step_hours, len(forecast))
        flows = results["flow"]
        storage_content = results["storage_content"][HEAT_STORAGE]

        applied = pd.DataFrame(
            {
                "heat demand": forecast["heat demand"].iloc[:applied_steps],
                "gas boiler": flows[(GAS_BOILER, HEAT_BUS)].iloc[
                    :applied_steps
                ],
                "heat pump": flows[(HEAT_PUMP, HEAT_BUS)].iloc[:applied_steps],
                "storage charge": flows[(HEAT_BUS, HEAT_STORAGE)].iloc[
                    :applied_steps
                ],
                "storage discharge": flows[(HEAT_STORAGE, HEAT_BUS)].iloc[
                    :applied_steps
                ],
                "unserved heat": flows[(UNSERVED_HEAT, HEAT_BUS)].iloc[
                    :applied_steps
                ],
                # solph returns one extra storage state: the initial state at
                # time point zero followed by the state after each time step.
                "storage content": storage_content.iloc[
                    1 : applied_steps + 1
                ].to_numpy(),
            },
            index=forecast.index[:applied_steps],
        )
        applied_windows.append(applied)
        initial_storage_level = _normalize_storage_level(
            float(storage_content.iloc[applied_steps]) / storage_capacity
        )

    # [rolling_horizon_end]
    return pd.concat(applied_windows)


def main():
    repository_root = Path(__file__).resolve().parents[3]
    input_data = (
        repository_root
        / "tutorials"
        / "introductory"
        / "district_heating_supply"
        / "input_data.csv"
    )
    data = pd.read_csv(input_data, sep=";", index_col=0, parse_dates=True)

    # Focus on the cold spell from the issue report. The full input data set is
    # used to keep the same fixed capacities and demand normalization in every
    # forecast window.
    cold_spell = data.loc["2019-01-12":"2019-02-03 23:00"]
    dispatch = run_rolling_horizon(
        cold_spell,
        horizon_hours=72,
        step_hours=24,
        gas_boiler_capacity=10,
        heat_pump_capacity=5,
        storage_capacity=175,
        solver="highs",
    )

    print(
        "Unserved heat over the cold spell: "
        f"{dispatch['unserved heat'].sum():.1f} MWh"
    )

    fig, (dispatch_ax, storage_ax) = plt.subplots(
        2, 1, figsize=(12, 8), sharex=True
    )
    dispatch_columns = [
        "gas boiler",
        "heat pump",
        "storage discharge",
        "unserved heat",
    ]
    dispatch[dispatch_columns].plot.area(
        ax=dispatch_ax,
        stacked=True,
        linewidth=0,
        alpha=0.8,
    )
    dispatch_ax.plot(
        dispatch.index,
        dispatch["heat demand"],
        color="black",
        label="heat demand",
        linewidth=1.5,
    )
    dispatch_ax.set_ylabel("Heat flow (MW)")
    dispatch_ax.legend(loc="upper left", ncol=3)
    dispatch_ax.grid(axis="y")

    storage_ax.plot(
        dispatch.index,
        dispatch["storage content"],
        color="#00395B",
    )
    storage_ax.set_ylabel("Storage content (MWh)")
    storage_ax.set_xlabel("Time")
    storage_ax.grid(axis="y")
    fig.tight_layout()
    plt.show()


if __name__ == "__main__":
    main()
