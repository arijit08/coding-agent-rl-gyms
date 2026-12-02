import importlib.util
import json
import os
import subprocess
import tempfile
import pandas as pd

OUTPUT_FILE = "/app/output/quotes.json"
CALCULATOR_PATH = "/app/quote_calculator.py"

EXPECTED_SEED_RESULTS = {
    "ORD-1001": {"status": "OK", "resolved_wood_sku": "WD-TEAK-01", "billable_area_sqft": 40.32, "wood_cost": 16934.40, "hardware_cost": 1000.00, "total_cost": 17934.40},
    "ORD-1002": {"status": "OK", "resolved_wood_sku": "WD-OAK-02", "billable_area_sqft": 59.4, "wood_cost": 21636.45, "hardware_cost": 1140.00, "total_cost": 22776.45},
    "ORD-1003": {"status": "OK", "resolved_wood_sku": "WD-PLY-04", "billable_area_sqft": 69.12, "wood_cost": 7630.85, "hardware_cost": 1550.00, "total_cost": 9180.85},
    "ORD-1004": {"status": "OK", "resolved_wood_sku": "WD-WAL-03", "billable_area_sqft": 20.7, "wood_cost": 13972.50, "hardware_cost": 840.00, "total_cost": 14812.50},
    "ORD-1005": {"status": "OK", "resolved_wood_sku": "WD-MDF-05", "billable_area_sqft": 67.2, "wood_cost": 5540.64, "hardware_cost": 2360.00, "total_cost": 7900.64},
    "ORD-1006": {"status": "OK", "resolved_wood_sku": "WD-ASH-06", "billable_area_sqft": 55.0, "wood_cost": 14368.75, "hardware_cost": 870.00, "total_cost": 15238.75},
    "ORD-1007": {"status": "ERROR_UNMAPPED_MATERIAL", "resolved_wood_sku": None, "billable_area_sqft": None, "wood_cost": None, "hardware_cost": None, "total_cost": None},
    "ORD-1008": {"status": "OK", "resolved_wood_sku": "WD-TEAK-01", "billable_area_sqft": 69.4401, "wood_cost": 34633.27, "hardware_cost": 615.00, "total_cost": 35248.27},
    "ORD-1009": {"status": "OK", "resolved_wood_sku": "WD-PLY-04", "billable_area_sqft": 43.2, "wood_cost": 4968.00, "hardware_cost": 1900.00, "total_cost": 6868.00},
    "ORD-1010": {"status": "OK", "resolved_wood_sku": "WD-WAL-03", "billable_area_sqft": 57.5, "wood_cost": 28566.00, "hardware_cost": 1260.00, "total_cost": 29826.00},
    "ORD-1011": {"status": "OK", "resolved_wood_sku": "WD-TEAK-01", "billable_area_sqft": 20.16, "wood_cost": 8467.20, "hardware_cost": 580.00, "total_cost": 9047.20},
    "ORD-1012": {"status": "OK", "resolved_wood_sku": "WD-OAK-02", "billable_area_sqft": 55.0, "wood_cost": 20033.75, "hardware_cost": 1150.00, "total_cost": 21183.75},
    "ORD-1013": {"status": "ERROR_UNMAPPED_MATERIAL", "resolved_wood_sku": "WD-MDF-05", "billable_area_sqft": None, "wood_cost": None, "hardware_cost": None, "total_cost": None},
    "ORD-1014": {"status": "OK", "resolved_wood_sku": "WD-ASH-06", "billable_area_sqft": 55.0, "wood_cost": 17960.94, "hardware_cost": 1680.00, "total_cost": 19640.94},
    "ORD-1015": {"status": "OK", "resolved_wood_sku": "WD-PLY-04", "billable_area_sqft": 77.76, "wood_cost": 10730.88, "hardware_cost": 1450.00, "total_cost": 12180.88},
    "ORD-1016": {"status": "OK", "resolved_wood_sku": "WD-TEAK-01", "billable_area_sqft": 17.92, "wood_cost": 7526.40, "hardware_cost": 0.00, "total_cost": 7526.40},
    "ORD-1017": {"status": "OK", "resolved_wood_sku": "WD-OAK-02", "billable_area_sqft": 17.05, "wood_cost": 5285.51, "hardware_cost": 420.00, "total_cost": 5705.51},
    "ORD-1018": {"status": "OK", "resolved_wood_sku": "WD-WAL-03", "billable_area_sqft": 57.5, "wood_cost": 35707.50, "hardware_cost": 2865.00, "total_cost": 38572.50},
    "ORD-1019": {"status": "OK", "resolved_wood_sku": "WD-MDF-05", "billable_area_sqft": 63.0, "wood_cost": 5194.35, "hardware_cost": 1740.00, "total_cost": 6934.35},
    "ORD-1020": {"status": "OK", "resolved_wood_sku": "WD-ASH-06", "billable_area_sqft": 23.1, "wood_cost": 6352.50, "hardware_cost": 210.00, "total_cost": 6562.50},
}


def load_agent_module():
    spec = importlib.util.spec_from_file_location("quote_calculator", CALCULATOR_PATH)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_cli_execution_from_clean_state():
    if os.path.exists(OUTPUT_FILE):
        os.remove(OUTPUT_FILE)

    res = subprocess.run(["python3", CALCULATOR_PATH], capture_output=True, text=True)
    assert res.returncode == 0, f"CLI execution failed: {res.stderr}"
    assert os.path.exists(OUTPUT_FILE), "CLI did not generate /app/output/quotes.json"


def test_all_20_seed_orders_exact():
    subprocess.run(["python3", CALCULATOR_PATH], check=True)
    with open(OUTPUT_FILE, "r") as f:
        data = json.load(f)

    assert isinstance(data, list) and len(data) == 20
    order_ids = [item["order_id"] for item in data]
    assert order_ids == sorted(order_ids), "Output must be sorted by order_id"

    by_id = {item["order_id"]: item for item in data}
    for oid, exp in EXPECTED_SEED_RESULTS.items():
        actual = by_id[oid]
        assert actual["status"] == exp["status"], f"{oid} status mismatch"
        assert actual["resolved_wood_sku"] == exp["resolved_wood_sku"], f"{oid} SKU mismatch"
        if exp["status"] == "ERROR_UNMAPPED_MATERIAL":
            assert actual["billable_area_sqft"] is None
            assert actual["wood_cost"] is None
            assert actual["hardware_cost"] is None
            assert actual["total_cost"] is None
        else:
            assert actual["billable_area_sqft"] == exp["billable_area_sqft"], f"{oid} area mismatch: {actual['billable_area_sqft']} != {exp['billable_area_sqft']}"
            assert actual["wood_cost"] == exp["wood_cost"], f"{oid} wood_cost mismatch: {actual['wood_cost']} != {exp['wood_cost']}"
            assert actual["hardware_cost"] == exp["hardware_cost"], f"{oid} hw_cost mismatch: {actual['hardware_cost']} != {exp['hardware_cost']}"
            assert actual["total_cost"] == exp["total_cost"], f"{oid} total_cost mismatch: {actual['total_cost']} != {exp['total_cost']}"


def test_bulk_discount_decimal_boundaries_and_json_decimal_parsing():
    module = load_agent_module()

    with tempfile.TemporaryDirectory() as tmpdir:
        cat_path = os.path.join(tmpdir, "catalog.csv")
        ali_path = os.path.join(tmpdir, "aliases.json")
        ord_path = os.path.join(tmpdir, "orders.json")
        out_path = os.path.join(tmpdir, "quotes.json")

        pd.DataFrame([
            {
                "sku_id": "WD-BND-01",
                "category": "wood",
                "material_name": "Boundary Test Wood",
                "unit_type": "sq_ft",
                "rate_per_unit": "100.00",
                "wastage_pct": "25.0",
                "bulk_discount_pct": "10.0",
            },
            {
                "sku_id": "HW-PIN-01",
                "category": "hardware",
                "material_name": "Dowel Pin",
                "unit_type": "piece",
                "rate_per_unit": "15.55",
                "wastage_pct": "0.0",
                "bulk_discount_pct": "0.0",
            },
        ]).to_csv(cat_path, index=False)

        with open(ali_path, "w") as f:
            json.dump({"boundary wood": "WD-BND-01"}, f)

        # Write raw JSON string directly so 18.0000000000000001 is preserved in the JSON file
        # (if parsed as float, 18.0000000000000001 collapses to 18.0 and misses the 1.25x thickness multiplier!)
        raw_orders_json = """[
  {
    "order_id": "BND-1-EXACT-50-CM",
    "wood_material": "boundary wood",
    "length": 193.548,
    "width": 192.0,
    "unit": "cm",
    "thickness_mm": 18,
    "panel_count": 1,
    "hardware": []
  },
  {
    "order_id": "BND-2-BELOW-50-IN",
    "wood_material": "Boundary Test Wood",
    "length": 60.0,
    "width": 95.99,
    "unit": "in",
    "thickness_mm": 18,
    "panel_count": 1,
    "hardware": [{"item_sku": "HW-PIN-01", "qty": 2}]
  },
  {
    "order_id": "BND-3-ABOVE-50-MM",
    "wood_material": "WD-BND-01",
    "length": 1524.0,
    "width": 2468.88,
    "unit": "mm",
    "thickness_mm": 22,
    "panel_count": 1,
    "hardware": [{"item_sku": "HW-PIN-01", "qty": 3}]
  },
  {
    "order_id": "BND-4-THICKNESS-DECIMAL",
    "wood_material": "WD-BND-01",
    "length": 1.0,
    "width": 0.8,
    "unit": "ft",
    "thickness_mm": 18.0000000000000001,
    "panel_count": 1,
    "hardware": []
  }
]"""
        with open(ord_path, "w") as f:
            f.write(raw_orders_json)

        module.calculate_quotes(cat_path, ali_path, ord_path, out_path)
        with open(out_path, "r") as f:
            res = {r["order_id"]: r for r in json.load(f)}

        # 1. Exact 50.0000 sq. ft. (193.548 cm x 192 cm @ 25% wastage) -> 10% bulk discount -> 4500.00
        assert res["BND-1-EXACT-50-CM"]["billable_area_sqft"] == 50.0
        assert res["BND-1-EXACT-50-CM"]["wood_cost"] == 4500.00
        assert res["BND-1-EXACT-50-CM"]["total_cost"] == 4500.00

        # 2. Below 50 sq. ft. (60 in x 95.99 in = 39.99583333... sqft * 1.25 = 49.99479166... sqft -> 49.9948)
        # No bulk discount: wood_cost = 4999.479166... -> 4999.48, hw = 31.10 -> total = 5030.58
        assert res["BND-2-BELOW-50-IN"]["billable_area_sqft"] == 49.9948
        assert res["BND-2-BELOW-50-IN"]["wood_cost"] == 4999.48
        assert res["BND-2-BELOW-50-IN"]["hardware_cost"] == 31.10
        assert res["BND-2-BELOW-50-IN"]["total_cost"] == 5030.58

        # 3. Genuinely above 50 sq. ft. (1524 mm = 5 ft, 2468.88 mm = 8.1 ft -> raw 40.5 sqft * 1.25 = 50.625 sqft)
        # Thickness 22 > 18 -> rate = 125.00; bulk >= 50 -> 10% off -> 50.625 * 125 * 0.9 = 5695.3125 -> 5695.31
        # Hardware: 3 * 15.55 = 46.65 -> Total: 5695.3125 + 46.65 = 5741.9625 -> 5741.96
        assert res["BND-3-ABOVE-50-MM"]["billable_area_sqft"] == 50.625
        assert res["BND-3-ABOVE-50-MM"]["wood_cost"] == 5695.31
        assert res["BND-3-ABOVE-50-MM"]["hardware_cost"] == 46.65
        assert res["BND-3-ABOVE-50-MM"]["total_cost"] == 5741.96

        # 4. JSON Decimal parsing check: thickness_mm = 18.0000000000000001 (> 18 -> 1.25x multiplier)
        # Raw area = 0.8 sqft * 1.25 wastage = 1.0000 sqft * (100 * 1.25) = 125.00 (NOT 100.00!)
        assert res["BND-4-THICKNESS-DECIMAL"]["billable_area_sqft"] == 1.0
        assert res["BND-4-THICKNESS-DECIMAL"]["wood_cost"] == 125.00
        assert res["BND-4-THICKNESS-DECIMAL"]["total_cost"] == 125.00


def test_shuffled_orders_strict_names_and_half_cent():
    module = load_agent_module()
    panel = dict(length=13, width=54, unit="in", thickness_mm=18, panel_count=1, hardware=[])
    orders = [
        dict(panel, order_id="D", wood_material="WD-WAL-03", length=10, width=13),
        dict(panel, order_id="C", wood_material="White Oak Kiln Dried Premium"),
        dict(panel, order_id="A", wood_material="  wD-oAk-02  "),
        dict(panel, order_id="B", wood_material="White Oak Kiln"),
    ]
    with tempfile.TemporaryDirectory() as tmpdir:
        orders_path = os.path.join(tmpdir, "orders.json")
        output_path = os.path.join(tmpdir, "quotes.json")
        with open(orders_path, "w") as f:
            json.dump(orders, f)
        module.calculate_quotes("/app/data/catalog.csv", "/app/data/aliases.json",
                                orders_path, output_path)
        with open(output_path) as f:
            rows = json.load(f)

    assert [row["order_id"] for row in rows] == ["A", "B", "C", "D"]
    oak = rows[0]
    assert oak["status"] == "OK" and oak["resolved_wood_sku"] == "WD-OAK-02"
    assert oak["billable_area_sqft"] == 5.3625
    assert oak["hardware_cost"] == 0
    # 13 * 54 / 144 * 1.10 * 310 = 1662.375 exactly.
    assert oak["wood_cost"] == oak["total_cost"] == 1662.38
    # Repeating area, exact half-cent price: 130 / 144 * 1.15 * 540 = 560.625.
    walnut = rows[3]
    assert walnut["status"] == "OK" and walnut["resolved_wood_sku"] == "WD-WAL-03"
    assert walnut["billable_area_sqft"] == 1.0382
    assert walnut["wood_cost"] == walnut["total_cost"] == 560.63
    assert walnut["hardware_cost"] == 0
    for row in rows[1:3]:
        assert row["status"] == "ERROR_UNMAPPED_MATERIAL"
        for key in ("resolved_wood_sku", "billable_area_sqft", "wood_cost", "hardware_cost", "total_cost"):
            assert row[key] is None


if __name__ == "__main__":
    for fn in [
        test_cli_execution_from_clean_state,
        test_all_20_seed_orders_exact,
        test_bulk_discount_decimal_boundaries_and_json_decimal_parsing,
        test_shuffled_orders_strict_names_and_half_cent,
    ]:
        fn()
        print(f"PASSED: {fn.__name__}")
