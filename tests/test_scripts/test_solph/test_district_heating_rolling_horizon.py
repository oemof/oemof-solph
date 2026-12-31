# SPDX-FileCopyrightText: oemof e.V. and contributors
#
# SPDX-License-Identifier: MIT

import runpy
from pathlib import Path

import pandas as pd
import pytest

SCRIPT_PATH = (
    Path(__file__).resolve().parents[3]
    / "tutorials"
    / "advanced"
    / "district_heating_rolling_horizon"
    / "district_heating_rolling_horizon.py"
)


def test_rolling_horizon_carries_storage_state_between_windows():
    run_rolling_horizon = runpy.run_path(str(SCRIPT_PATH))[
        "run_rolling_horizon"
    ]
    index = pd.date_range("2019-01-01", periods=8, freq="h")
    data = pd.DataFrame(
        {
            "heat demand": [6.0] * len(index),
            "gas price": [24.0] * len(index),
            "el_spot_price": [20.0] * len(index),
        },
        index=index,
    )

    dispatch = run_rolling_horizon(
        data,
        horizon_hours=4,
        step_hours=2,
        gas_boiler_capacity=3,
        heat_pump_capacity=2,
        storage_capacity=50,
        solver="highs",
    )

    assert len(dispatch) == len(data)
    assert dispatch.index.equals(index)
    assert dispatch["unserved heat"].sum() == 0
    assert (dispatch["storage content"].diff().dropna() < 0).all()
    assert dispatch["storage content"].iloc[-1] < 25.0


def test_rolling_horizon_handles_csv_index_and_partial_final_window():
    run_rolling_horizon = runpy.run_path(str(SCRIPT_PATH))[
        "run_rolling_horizon"
    ]
    index = pd.DatetimeIndex(
        pd.date_range("2019-01-01", periods=8, freq="h").values
    )
    assert index.freq is None
    data = pd.DataFrame(
        {
            "heat demand": [6.0] * len(index),
            "gas price": [24.0] * len(index),
            "el_spot_price": [20.0] * len(index),
        },
        index=index,
    )

    dispatch = run_rolling_horizon(
        data,
        horizon_hours=4,
        step_hours=3,
        gas_boiler_capacity=3,
        heat_pump_capacity=2,
        storage_capacity=50,
        solver="highs",
    )

    assert len(dispatch) == len(data)
    assert dispatch.index.equals(index)
    assert dispatch["unserved heat"].sum() == 0


def test_rolling_horizon_rejects_initial_storage_below_minimum():
    run_rolling_horizon = runpy.run_path(str(SCRIPT_PATH))[
        "run_rolling_horizon"
    ]
    index = pd.date_range("2019-01-01", periods=1, freq="h")
    data = pd.DataFrame(
        {
            "heat demand": [6.0],
            "gas price": [24.0],
            "el_spot_price": [20.0],
        },
        index=index,
    )

    with pytest.raises(
        ValueError,
        match=r"initial_storage_level must be between 0\.1 and 1",
    ):
        run_rolling_horizon(data, initial_storage_level=0.05)


def test_rolling_horizon_rounds_minimum_soc_for_next_window():
    run_rolling_horizon = runpy.run_path(str(SCRIPT_PATH))[
        "run_rolling_horizon"
    ]
    index = pd.date_range("2019-01-01", periods=3, freq="h")
    data = pd.DataFrame(
        {
            "heat demand": [6.0] * len(index),
            "gas price": [24.0] * len(index),
            "el_spot_price": [20.0] * len(index),
        },
        index=index,
    )

    dispatch = run_rolling_horizon(
        data,
        horizon_hours=2,
        step_hours=1,
        initial_storage_level=0.1,
        gas_boiler_capacity=3,
        heat_pump_capacity=2,
        storage_capacity=43,
        solver="highs",
    )

    assert len(dispatch) == len(data)
    assert dispatch["storage content"].iloc[0] == pytest.approx(4.3)


def test_rolling_horizon_requires_datetime_index():
    run_rolling_horizon = runpy.run_path(str(SCRIPT_PATH))[
        "run_rolling_horizon"
    ]
    data = pd.DataFrame(
        {
            "heat demand": [6.0],
            "gas price": [24.0],
            "el_spot_price": [20.0],
        }
    )

    with pytest.raises(
        TypeError, match="data must have an hourly DatetimeIndex"
    ):
        run_rolling_horizon(data)
