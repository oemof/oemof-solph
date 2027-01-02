# -*- coding: utf-8 -*-

"""
A Node to be used as base class in solph models

SPDX-FileCopyrightText: Deutsches Zentrum für Luft- und Raumfahrt (DLR)
SPDX-FileCopyrightText: Patrik Schönfeldt

SPDX-License-Identifier: MIT

"""

from collections.abc import Hashable

from pyomo.core.base.block import ScalarBlock

from oemof import network
from oemof.solph.flows import Flow


class Node(network.Node):
    def __init__(
        self,
        label: Hashable = None,
        *,
        inputs: dict[network.Node, Flow] | None = None,
        outputs: dict[network.Node, Flow] | None = None,
        parent_node: network.Node | None = None,
        custom_properties: dict | None = None,
    ):
        super().__init__(
            label,
            inputs=inputs,
            outputs=outputs,
            parent_node=parent_node,
            custom_properties=custom_properties,
        )

    def required_blocks(self) -> list[ScalarBlock]:
        """
        Return list of Blocks required for the constraints and objective
        functions for the present Node (first entries to be considered first).

        If a Node has sub-nodes, you can name the required Blocks for the
        sub-nodes before the Block for the current Node and be sure the
        variables exist when the parent-node Block is created.
        """
        return []
