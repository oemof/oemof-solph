# SPDX-FileCopyrightText: oemof developer group
#
# SPDX-License-Identifier: MIT

import pandas as pd
import pytest

from oemof import solph


def test_model_rejects_flow_to_node_outside_energy_system():
    time_index = pd.date_range("2024-01-01", periods=3, freq="h")
    energy_system = solph.EnergySystem(timeindex=time_index)
    bus = solph.Bus(label="bus")
    outside = solph.Bus(label="outside")
    source = solph.components.Source(
        label="source", outputs={outside: solph.Flow()}
    )
    energy_system.add(bus, source)
    with pytest.raises(RuntimeError, match="not part of EnergySystem"):
        solph.Model(energy_system)
