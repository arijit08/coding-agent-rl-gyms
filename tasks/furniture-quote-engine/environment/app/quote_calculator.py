import json
import os
import pandas as pd

DEFAULT_FALLBACK_WOOD_RATE = 250.0
DEFAULT_FALLBACK_HW_RATE = 150.0


def calculate_quotes(catalog_path, aliases_path, orders_path, output_path):
    catalog_df = pd.read_csv(catalog_path)
    with open(orders_path, "r") as f:
        orders = json.load(f)

    results = []
    for order in orders:
        mat_query = str(order.get("wood_material", "")).strip().lower()

        matched_row = None
        for _, row in catalog_df[catalog_df["category"] == "wood"].iterrows():
            if mat_query in str(row["material_name"]).lower() or str(row["material_name"]).lower() in mat_query:
                matched_row = row
                break

        if matched_row is not None:
            sku = matched_row["sku_id"]
            rate = float(matched_row["rate_per_unit"])
            wastage = float(matched_row["wastage_pct"])
        else:
            sku = "ESTIMATED-DEFAULT"
            rate = DEFAULT_FALLBACK_WOOD_RATE
            wastage = 10.0

        length = float(order["length"])
        width = float(order["width"])
        if order["unit"] in ["mm", "cm"]:
            length = length / 100.0
            width = width / 100.0
        elif order["unit"] == "in":
            length = length / 10.0
            width = width / 10.0

        raw_area = length * width * int(order.get("panel_count", 1))
        wood_cost = raw_area * rate

        hw_cost = 0.0
        for hw in order.get("hardware", []):
            hw_rows = catalog_df[catalog_df["sku_id"] == hw["item_sku"]]
            if not hw_rows.empty:
                hw_rate = float(hw_rows.iloc[0]["rate_per_unit"])
            else:
                hw_rate = DEFAULT_FALLBACK_HW_RATE
            hw_cost += hw_rate * int(hw["qty"])

        total_cost = (wood_cost + hw_cost) * (1.0 + wastage / 100.0)

        results.append({
            "order_id": order["order_id"],
            "status": "OK",
            "resolved_wood_sku": sku,
            "billable_area_sqft": round(raw_area, 4),
            "wood_cost": round(wood_cost, 2),
            "hardware_cost": round(hw_cost, 2),
            "total_cost": round(total_cost, 2),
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
