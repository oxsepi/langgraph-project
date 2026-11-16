from __future__ import annotations

import pytest

from langgraph_project.tests.fixtures.warehouse_catalog import (
    RIG_INVENTORY_DATABASE,
    query_simulated_inventory,
)


def test_query_rig_inventory_all_items():
    data = query_simulated_inventory(category="all", available_only=False)

    assert data["matched_count"] == len(RIG_INVENTORY_DATABASE)
    assert len(data["items"]) == len(RIG_INVENTORY_DATABASE)


def test_query_rig_inventory_filter_by_category():
    data = query_simulated_inventory(category="drill_bit", available_only=True)

    # 4 drill bits exist, but 1 is out of stock, so available = 3
    assert data["matched_count"] == 3
    for item in data["items"]:
        assert item["category"] == "drill_bit"
        assert item["stock_quantity"] > 0


def test_query_rig_inventory_filter_by_high_pressure():
    # Looking for bits capable of handling at least 5000 PSI (critical well conditions)
    data = query_simulated_inventory(
        category="drill_bit",
        min_pressure_psi=5000.0,
        available_only=True,
    )

    # Should find 6000 PSI HD Bit and 10000 PSI UHP Bit (2 items)
    assert data["matched_count"] == 2
    item_ids = {it["item_id"] for it in data["items"]}
    assert "BIT-PDC-850-HD" in item_ids
    assert "BIT-PDC-850-UHP" in item_ids

    # 4000 PSI bit should be excluded because 4000 < 5000
    assert "BIT-RC-1225-STD" not in item_ids


def test_query_rig_inventory_no_matches_returns_empty_list():
    data = query_simulated_inventory(
        category="drill_bit",
        min_pressure_psi=15000.0,
        available_only=True,
    )

    assert data["matched_count"] == 0
    assert data["items"] == []
