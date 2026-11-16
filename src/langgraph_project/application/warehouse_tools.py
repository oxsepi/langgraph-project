from __future__ import annotations

from dataclasses import dataclass, asdict
import json
from typing import Any, Sequence
from langchain_core.tools import tool


@dataclass(frozen=True, slots=True)
class InventoryItem:
    item_id: str
    name: str
    category: str  # "drill_bit", "bop_seal", "mud_additive", "valve"
    size_inch: float | None
    max_pressure_rating_psi: float
    stock_quantity: int
    shelf_location: str
    status: str  # "certified_available", "quarantined", "out_of_stock"


# Simulated enterprise warehouse inventory database
RIG_INVENTORY_DATABASE: list[InventoryItem] = [
    InventoryItem(
        item_id="BIT-PDC-850-HD",
        name="8.5 inch PDC Drill Bit (Heavy Duty - 5 Blades)",
        category="drill_bit",
        size_inch=8.5,
        max_pressure_rating_psi=6000.0,
        stock_quantity=4,
        shelf_location="Yard Rack B-12",
        status="certified_available",
    ),
    InventoryItem(
        item_id="BIT-RC-1225-STD",
        name="12.25 inch Roller Cone Drill Bit (Medium Formation)",
        category="drill_bit",
        size_inch=12.25,
        max_pressure_rating_psi=4000.0,
        stock_quantity=2,
        shelf_location="Yard Rack A-04",
        status="certified_available",
    ),
    InventoryItem(
        item_id="BIT-PDC-850-UHP",
        name="8.5 inch PDC Drill Bit (Ultra-High Pressure / High-Temp)",
        category="drill_bit",
        size_inch=8.5,
        max_pressure_rating_psi=10000.0,
        stock_quantity=1,
        shelf_location="High-Pressure Vault C-01",
        status="certified_available",
    ),
    InventoryItem(
        item_id="BIT-CORE-600",
        name="6.0 inch Diamond Coring Bit",
        category="drill_bit",
        size_inch=6.0,
        max_pressure_rating_psi=5000.0,
        stock_quantity=0,
        shelf_location="Yard Rack D-02",
        status="out_of_stock",
    ),
    InventoryItem(
        item_id="SEAL-BOP-1150",
        name="11 inch 5000 PSI Annular BOP Packing Element",
        category="bop_seal",
        size_inch=11.0,
        max_pressure_rating_psi=5000.0,
        stock_quantity=5,
        shelf_location="Warehouse Room S-03",
        status="certified_available",
    ),
    InventoryItem(
        item_id="SEAL-RAM-1000",
        name="5 inch Pipe Ram Replacement Packers (10000 PSI)",
        category="bop_seal",
        size_inch=5.0,
        max_pressure_rating_psi=10000.0,
        stock_quantity=3,
        shelf_location="Warehouse Room S-05",
        status="certified_available",
    ),
]


@tool
def query_rig_inventory(
    category: str = "all",
    min_pressure_psi: float | None = None,
    available_only: bool = True,
) -> str:
    """Query rig base warehouse inventory for equipment, drill bits, and high-pressure seals.
    
    Args:
        category: Filter by category ('drill_bit', 'bop_seal', or 'all').
        min_pressure_psi: Minimum required pressure rating in PSI (e.g., 4500 to match critical downhole pressure).
        available_only: If True, only returns items currently in stock (> 0).
    """
    cat_filter = category.strip().lower()
    matches = []

    for item in RIG_INVENTORY_DATABASE:
        if cat_filter not in ("all", "*") and item.category != cat_filter:
            continue

        if min_pressure_psi is not None and item.max_pressure_rating_psi < min_pressure_psi:
            continue

        if available_only and (item.stock_quantity <= 0 or item.status != "certified_available"):
            continue

        matches.append(asdict(item))

    result_payload = {
        "matched_count": len(matches),
        "filter_criteria": {
            "category": category,
            "min_pressure_psi": min_pressure_psi,
            "available_only": available_only,
        },
        "items": matches,
    }

    return json.dumps(result_payload, ensure_ascii=False)
