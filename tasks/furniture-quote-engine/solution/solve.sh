#!/usr/bin/env bash
set -euo pipefail

cat << 'EOF' > /app/quote_calculator.py
import json
import os
from decimal import Decimal
from fractions import Fraction
import pandas as pd

UNIT_DIVISORS = {
    "ft": Decimal("1"),
    "in": Decimal("12"),
    "cm": Decimal("30.48"),
    "mm": Decimal("304.8"),
}


def half_up(value: Fraction, places: int) -> Fraction:
    """Round exactly, including ties after repeating unit conversions."""
    scale = 10 ** places
    whole, remainder = divmod(abs(value.numerator) * scale, value.denominator)
    if 2 * remainder >= value.denominator:
        whole += 1
    return Fraction(-whole if value < 0 else whole, scale)


def calculate_quotes(catalog_path, aliases_path, orders_path, output_path):
    catalog_df = pd.read_csv(catalog_path, dtype=str)
    with open(aliases_path, "r") as f:
        aliases = {k.strip().lower(): v.strip() for k, v in json.load(f).items()}
    with open(orders_path, "r") as f:
        orders = json.load(f, parse_float=Decimal, parse_int=Decimal)

    wood_by_sku = {}
    wood_by_name = {}
    hw_by_sku = {}

    for _, row in catalog_df.iterrows():
        sku = str(row["sku_id"]).strip()
        cat = str(row["category"]).strip().lower()
        name = str(row["material_name"]).strip().lower()
        if cat == "wood":
            wood_by_sku[sku.lower()] = row
            wood_by_name[name] = row
        elif cat == "hardware":
            hw_by_sku[sku] = row

    results = []
    for order in sorted(orders, key=lambda x: x["order_id"]):
        order_id = order["order_id"]
        raw_mat = str(order.get("wood_material", "")).strip().lower()

        wood_row = None
        if raw_mat in wood_by_sku:
            wood_row = wood_by_sku[raw_mat]
        elif raw_mat in wood_by_name:
            wood_row = wood_by_name[raw_mat]
        elif raw_mat in aliases:
            mapped_sku = aliases[raw_mat].lower()
            wood_row = wood_by_sku.get(mapped_sku)

        hw_cost = Fraction(0)
        hw_valid = True
        for hw in order.get("hardware", []):
            hw_sku = str(hw.get("item_sku", "")).strip()
            if hw_sku not in hw_by_sku:
                hw_valid = False
                break
            hw_rate = Fraction(hw_by_sku[hw_sku]["rate_per_unit"].strip())
            hw_cost += hw_rate * Fraction(hw["qty"])

        unit = str(order.get("unit", "")).strip().lower()
        if wood_row is None or not hw_valid or unit not in UNIT_DIVISORS:
            results.append({
                "order_id": order_id,
                "status": "ERROR_UNMAPPED_MATERIAL",
                "resolved_wood_sku": str(wood_row["sku_id"]).strip() if wood_row is not None else None,
                "billable_area_sqft": None,
                "wood_cost": None,
                "hardware_cost": None,
                "total_cost": None,
            })
            continue

        # Keep the conversion denominator through pricing, including half-cent ties.
        divisor = Fraction(UNIT_DIVISORS[unit])
        panel_area = Fraction(order["length"]) * Fraction(order["width"])
        raw_area_sqft = panel_area * Fraction(order.get("panel_count", 1)) / divisor**2
        wastage = Fraction(wood_row["wastage_pct"].strip()) / 100
        billable_area_sqft = raw_area_sqft * (1 + wastage)

        rate = Fraction(wood_row["rate_per_unit"].strip())
        if Decimal(order.get("thickness_mm", 18)) > 18:
            rate *= Fraction(5, 4)
        wood_cost = billable_area_sqft * rate
        if half_up(billable_area_sqft, 9) >= 50:
            discount = Fraction(wood_row["bulk_discount_pct"].strip()) / 100
            wood_cost *= 1 - discount

        total_cost = wood_cost + hw_cost

        results.append({
            "order_id": order_id,
            "status": "OK",
            "resolved_wood_sku": str(wood_row["sku_id"]).strip(),
            "billable_area_sqft": float(half_up(billable_area_sqft, 4)),
            "wood_cost": float(half_up(wood_cost, 2)),
            "hardware_cost": float(half_up(hw_cost, 2)),
            "total_cost": float(half_up(total_cost, 2)),
        })

    os.makedirs(os.path.dirname(output_path), exist_ok=True)
    with open(output_path, "w") as f:
        json.dump(results, f, indent=2)
    return results


if __name__ == "__main__":
    calculate_quotes(
        "/app/data/catalog.csv",
        "/app/data/aliases.json",
        "/app/data/orders.json",
        "/app/output/quotes.json",
    )
EOF

python3 /app/quote_calculator.py
