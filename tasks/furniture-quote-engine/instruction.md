# Fix Silent Rate Fallbacks, Floating-Point Boundary Drift, and Mixed-Unit Math in Furniture Quote Calculator

You are working in `/app`, which contains a Python cost-estimation module (`/app/quote_calculator.py`) for a custom furniture manufacturer, along with reference supplier data in `/app/data/`.

Currently, `/app/quote_calculator.py` produces inaccurate customer quotes because the original implementation:
1. Uses naive substring matching with default fallback averages when material names do not match `catalog.csv` verbatim.
2. Parses JSON numbers as IEEE-754 binary floats and uses float unit conversions across `mm`, `cm`, `in`, and `ft`, suffering from precision loss and boundary drift (e.g., coercing `18.0000000000000001` to `18.0` or evaluating a true `50.0` sq. ft. area as `49.99999999999999`).
3. Miscalculates kerf/wastage multipliers and thickness tiers.

## Your Task

Fix `/app/quote_calculator.py` (ensuring it can be executed both as a CLI script `python3 /app/quote_calculator.py` and imported via `calculate_quotes(catalog_path, aliases_path, orders_path, output_path)`) according to the following exact specification:

1. **Strict Material & Alias Resolution:**
   - Resolve `wood_material` in each order against `/app/data/catalog.csv` (`sku_id` or exact `material_name`, case-insensitive after stripping leading/trailing whitespace) OR via the canonical mapping in `/app/data/aliases.json` (which maps normalized lowercase alias strings to `sku_id`).
   - Do **not** use fuzzy substring matching or fallback average rates. If an order's `wood_material`, `unit` (must be one of `"mm"`, `"cm"`, `"in"`, `"ft"`), or any hardware `item_sku` cannot be resolved to an exact catalog entry, mark the order with:
     - `"status": "ERROR_UNMAPPED_MATERIAL"`
     - `"resolved_wood_sku"`: the resolved wood `sku_id` string if `wood_material` itself was valid, otherwise `null`
     - `"billable_area_sqft": null`, `"wood_cost": null`, `"hardware_cost": null`, `"total_cost": null`

2. **Decimal-Safe JSON Parsing, Unit Normalization & Surface Area Calculation:**
   - Parse JSON numbers directly into `decimal.Decimal` (e.g., `json.load(f, parse_float=Decimal, parse_int=Decimal)`) and read catalog numbers as strings/Decimals so no intermediate IEEE-754 float rounding occurs.
   - Use the following number of units per foot for both dimensions.
     - `"ft"`: divide by `Decimal("1")`
     - `"in"`: divide by `Decimal("12")`
     - `"cm"`: divide by `Decimal("30.48")`
     - `"mm"`: divide by `Decimal("304.8")`
   - Compute `raw_area_sqft = (length * width * panel_count) / unit_divisor**2`. Preserve exact ratios through pricing, including half-cent ties when unit conversions produce repeating decimals. You may convert the parsed decimals to fractions.
   - Thickness multiplier: if `thickness_mm > Decimal("18")`, multiply the base wood rate per sq. ft. by `Decimal("1.25")`; otherwise `Decimal("1.0")`.

3. **Kerf / Wastage & Tiered Bulk Discount Boundary:**
   - Apply the catalog `wastage_pct` strictly to the wood area:
     `billable_area_sqft = raw_area_sqft * (Decimal("1") + Decimal(str(wastage_pct)) / Decimal("100"))`
   - Compare `billable_area_sqft` (rounded half up to 9 decimal places for this comparison only) against `Decimal("50")`:
     - If `billable_area_sqft >= Decimal("50")`, apply `bulk_discount_pct`:
       `wood_cost = billable_area_sqft * effective_rate_per_sqft * (Decimal("1") - Decimal(str(bulk_discount_pct)) / Decimal("100"))`
     - Otherwise:
       `wood_cost = billable_area_sqft * effective_rate_per_sqft`

4. **Hardware Aggregation & Rounding (`ROUND_HALF_UP`):**
   - Sum hardware costs from the order's `hardware` list (`Decimal(qty) * Decimal(str(catalog_unit_price))`). Hardware is NOT subject to wood wastage or wood bulk discounts.
   - Round output fields using `ROUND_HALF_UP`:
     - `billable_area_sqft`: 4 decimal places (`float`)
     - `wood_cost`: 2 decimal places (`float`)
     - `hardware_cost`: 2 decimal places (`float`)
     - `total_cost`: `round(wood_cost_unrounded + hardware_cost_unrounded, 2)` using `ROUND_HALF_UP` (`float`)

5. **CLI & Output Format:**
   - Running `python3 /app/quote_calculator.py` must process `/app/data/catalog.csv`, `/app/data/aliases.json`, and `/app/data/orders.json`, writing `/app/output/quotes.json`.
   - For both the CLI and the imported function, the output file must be a JSON list of objects sorted ascending by `order_id`, each containing:
     `order_id`, `status`, `resolved_wood_sku`, `billable_area_sqft`, `wood_cost`, `hardware_cost`, and `total_cost`.

Submit all implementation changes in /app/quote_calculator.py. The verifier copies this file into a fresh environment with the original inputs and dependencies.
