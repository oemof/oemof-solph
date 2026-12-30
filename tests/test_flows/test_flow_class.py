# SPDX-FileCopyrightText: oemof e.V. and contributors

# -*- coding: utf-8 -

"""Testing the flows.

This file is part of project oemof (github.com/oemof/oemof). It's copyrighted
by the contributors recorded in the version control history of the file,
available from its original location oemof/tests/test_components.py

SPDX-License-Identifier: MIT
"""

import numpy as np
import pandas as pd
import pytest

from oemof.solph import NonConvex
from oemof.solph.flows import Flow


def test_custom_properties():
    flow1 = Flow(custom_properties={"prop": 1})
    assert flow1.custom_properties["prop"] == 1

    # --- BEGIN: The following code can be removed for versions >= v0.7 ---
    with pytest.warns(
        FutureWarning,
        match="For backward compatibility,",
    ):
        flow2 = Flow(custom_attributes={"attribute": 1})
        assert flow2.attribute == 1
        assert flow2.custom_properties["attribute"] == 1

    with pytest.raises(
        AttributeError,
        match="Both options cannot be set at the same time.",
    ):
        Flow(
            custom_attributes={"attribute": 1},
            custom_properties={"prop": 1},
        )
    # --- END ---


def test_flow_nominal_capacity():
    capacity_series = [1, 2]
    capacity_scalar = 3

    flow = Flow(nominal_capacity=capacity_series)
    np.testing.assert_equal(flow.nominal_capacity, capacity_series)

    flow = Flow(nominal_capacity=capacity_scalar)
    assert flow.nominal_capacity == capacity_scalar


def test_source_with_full_load_time_max():
    flow = Flow(nominal_capacity=1, full_load_time_max=2)

    assert flow.nominal_capacity == 1
    assert flow.full_load_time_max == 2


def test_fix_flow():
    fix_values = [1, 2, 3]

    flow = Flow(
        nominal_capacity=12,
        fix=fix_values,
    )
    np.testing.assert_equal(flow.fix, fix_values)

    with pytest.raises(AttributeError, match="If fix is set in a flow"):
        _ = Flow(fix=fix_values)


def test_nonconvex_positive_gradient_error():
    """Testing nonconvex positive gradient error."""
    msg = (
        "You specified a positive gradient in your nonconvex "
        "option. This cannot be combined with a positive or a "
        "negative gradient for a standard flow!"
    )

    with pytest.raises(ValueError, match=msg):
        Flow(
            nonconvex=NonConvex(
                positive_gradient_limit=0.03,
            ),
            positive_gradient_limit=0.03,
        )


def test_non_convex_negative_gradient_error():
    """Testing non-convex positive gradient error."""
    msg = (
        "You specified a negative gradient in your nonconvex "
        "option. This cannot be combined with a positive or a "
        "negative gradient for a standard flow!"
    )

    with pytest.raises(ValueError, match=msg):
        Flow(
            nonconvex=NonConvex(
                negative_gradient_limit=0.03,
            ),
            positive_gradient_limit=0.03,
        )


def test_fix_sequence():
    flow = Flow(nominal_capacity=4, fix=[0.3, 0.2, 0.7])

    assert flow.fix[0] == 0.3
    assert flow.fix[1] == 0.2
    assert flow.fix[2] == 0.7


def test_fix_sequence_non_nominal():
    # TODO: This is possibly a duplication with test_solph_network_classes.py
    """Attribute fix needs nominal_capacity"""
    with pytest.raises(AttributeError):
        Flow(fix=[0.3, 0.2, 0.7])


def test_sequence_bounds_require_nominal_capacity_beyond_first_step():
    """Non-default minimum/maximum at t > 0 must still require capacity."""
    with pytest.raises(
        AttributeError, match="If minimum is set in a flow"
    ):
        Flow(minimum=[0.0, 0.5])

    with pytest.raises(
        AttributeError, match="If minimum is set in a flow"
    ):
        Flow(minimum=np.array([0.0, 0.2]))

    with pytest.raises(
        AttributeError, match="If maximum is set in a flow"
    ):
        Flow(maximum=[1.0, 0.5])

    with pytest.raises(
        AttributeError, match="If maximum is set in a flow"
    ):
        Flow(maximum=pd.Series([1.0, 0.8]))


def test_fix_rejects_array_or_series_bounds():
    """Combining fix with array/Series bounds raises AttributeError."""
    with pytest.raises(
        AttributeError,
        match="It is not allowed to define `minimum`/`maximum` if `fix`",
    ):
        Flow(
            nominal_capacity=10,
            fix=[0.5, 0.5],
            minimum=np.array([0.1, 0.2]),
        )

    with pytest.raises(
        AttributeError,
        match="It is not allowed to define `minimum`/`maximum` if `fix`",
    ):
        Flow(
            nominal_capacity=10,
            fix=[0.5, 0.5],
            maximum=pd.Series([0.8, 0.9]),
        )


def test_bidirectional_warning_complete_and_accepts_array_minimum():
    """Deprecated bidirectional emits full warning and handles array min."""
    with pytest.warns(
        FutureWarning,
        match=(
            "removed in a future version. It is recommended to "
            "set a negative value for `minimum` instead."
        ),
    ):
        flow = Flow(bidirectional=True)
    assert flow.bidirectional is True
    assert flow.minimum[0] == -1

    with pytest.warns(FutureWarning, match="removed in a future version"):
        flow_arr = Flow(
            nominal_capacity=10,
            bidirectional=True,
            minimum=np.array([0.0, 0.5]),
        )
    assert flow_arr.bidirectional is True
    np.testing.assert_equal(flow_arr.minimum, [0.0, 0.5])
