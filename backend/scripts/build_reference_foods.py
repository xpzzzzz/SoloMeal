"""Build the bundled nutrition reference library from USDA FoodData Central SR Legacy.

Input is a directory with SR Legacy CSV files: either the full release
(FoodData_Central_sr_legacy_food_csv_2018-04.zip, extracted) or the committed subset in
app/data/nutrition/fdc-sr-legacy-2018-04-subset. Columns are read by name, so both work
and must produce byte-identical output. The Chinese names, aliases, food groups, portion
choices and edible fractions come from mapping-v1.csv, which is this project's own work.

    python scripts/build_reference_foods.py --fdc-dir <dir> [--check]
"""
import argparse
import csv
import json
import sys
from decimal import Decimal
from pathlib import Path

DATA = Path(__file__).resolve().parents[1] / "app" / "data" / "nutrition"
MAPPING = DATA / "mapping-v1.csv"
OUTPUT = DATA / "reference-foods-v1.json"
SUBSET = DATA / "fdc-sr-legacy-2018-04-subset"
DATASET_VERSION = "reference-foods-v1"

SOURCE = {
    "name": "USDA FoodData Central, SR Legacy (April 2018)",
    "citation": "U.S. Department of Agriculture, Agricultural Research Service. "
                "FoodData Central, 2019. fdc.nal.usda.gov",
    "license": "CC0 1.0 Universal (public domain dedication)",
    "archive": "FoodData_Central_sr_legacy_food_csv_2018-04.zip",
    "archive_sha256": "b80817294b8850530aaedf2e515c02593b1824f763a0ff356e5c2081643e6fd0",
    "refuse_archive": "sr28asc.zip",
    "refuse_archive_sha256": "8308fd1d224ef1e5331093748007180da01a7ac713cbac6a1f5bc2a03e1ee70a",
}

# Output key -> FDC nutrient id. Values are per 100 g edible portion, in the unit in the key.
NUTRIENTS = (
    ("energy_kcal", 1008),
    ("protein_g", 1003),
    ("fat_g", 1004),
    ("carbohydrate_g", 1005),
    ("fiber_g", 1079),
    ("sugars_g", 2000),
    ("sodium_mg", 1093),
    ("saturated_fat_g", 1258),
    ("calcium_mg", 1087),
    ("iron_mg", 1089),
    ("potassium_mg", 1092),
    ("vitamin_c_mg", 1162),
    ("vitamin_a_ug", 1106),
)
UNITS = {"energy_kcal": "KCAL", "vitamin_a_ug": "UG"}

FOOD_GROUPS = ("grain", "tuber", "vegetable", "fruit", "meat", "aquatic", "egg", "dairy",
               "soy_nut", "oil", "salt", "sugar", "condiment", "other")

# US customary volumes used by SR Legacy household measures, in millilitres.
CUP_ML = Decimal("236.5882365")
VOLUME_ML = {
    "cup": CUP_ML,
    "cup (8 fl oz)": CUP_ML,
    "tbsp": CUP_ML / 16,
    "fl oz": CUP_ML / 8,
}


def read_csv(path):
    with path.open(encoding="utf-8", newline="") as stream:
        yield from csv.DictReader(stream)


def number(text):
    value = Decimal(text)
    return format(value.normalize(), "f") if value else "0"


def build(fdc_dir, mapping_path=MAPPING):
    fdc_dir = Path(fdc_dir)
    mapping = list(read_csv(mapping_path))
    wanted = {row["fdc_id"] for row in mapping}
    portions_wanted = {row[key] for row in mapping for key in ("piece_portion_id", "ml_portion_id") if row[key]}
    nutrient_ids = {str(nid): key for key, nid in NUTRIENTS}

    units = {row["id"]: row["unit_name"] for row in read_csv(fdc_dir / "nutrient.csv") if row["id"] in nutrient_ids}
    for key, nid in NUTRIENTS:
        expected = UNITS.get(key, key.rsplit("_", 1)[1].upper())
        if units.get(str(nid)) != expected:
            raise ValueError(f"FDC nutrient {nid} unit {units.get(str(nid))!r} does not match {key}")

    foods = {row["fdc_id"]: row for row in read_csv(fdc_dir / "food.csv") if row["fdc_id"] in wanted}
    values = {}
    for row in read_csv(fdc_dir / "food_nutrient.csv"):
        if row["fdc_id"] in wanted and row["nutrient_id"] in nutrient_ids and row["amount"] != "":
            per_food = values.setdefault(row["fdc_id"], {})
            key = nutrient_ids[row["nutrient_id"]]
            if key in per_food:
                raise ValueError(f"Duplicate FDC value {row['fdc_id']}/{row['nutrient_id']}")
            per_food[key] = number(row["amount"])
    portions = {row["id"]: row for row in read_csv(fdc_dir / "food_portion.csv") if row["id"] in portions_wanted}

    seen_ids, seen_names, output = set(), {}, []
    for row in mapping:
        if row["id"] in seen_ids:
            raise ValueError(f"Duplicate reference id {row['id']}")
        seen_ids.add(row["id"])
        if row["food_group"] not in FOOD_GROUPS:
            raise ValueError(f"Unknown food group {row['food_group']} for {row['id']}")
        aliases = [alias for alias in row["aliases"].split("|") if alias]
        for name in (row["name"], *aliases):
            if name in seen_names:
                raise ValueError(f"Name {name} is used by {seen_names[name]} and {row['id']}")
            seen_names[name] = row["id"]
        food = foods.get(row["fdc_id"])
        if food is None or food["data_type"] != "sr_legacy_food":
            raise ValueError(f"FDC food {row['fdc_id']} missing for {row['id']}")
        per_100g = dict(values.get(row["fdc_id"], {}))
        assumed_zero = [key for key in row["assume_zero"].split("|") if key]
        for key in assumed_zero:
            if key not in nutrient_ids.values() or key in per_100g:
                raise ValueError(f"assume_zero {key} is not a missing nutrient of {row['id']}")
            per_100g[key] = "0"
        entry = {
            "id": row["id"],
            "name": row["name"],
            "aliases": aliases,
            "food_group": row["food_group"],
            "per_100g": {key: per_100g[key] for key, _ in NUTRIENTS if key in per_100g},
            "assumed_zero": assumed_zero,
            "edible_fraction": number(row["edible_fraction"] or "1"),
            "grams_per_piece": None,
            "g_per_ml": None,
            "fdc_id": int(row["fdc_id"]),
            "fdc_description": food["description"],
            "note": row["note"],
        }
        if row["piece_portion_id"]:
            portion = portion_for(portions, row["piece_portion_id"], row["fdc_id"])
            entry["grams_per_piece"] = number(portion["gram_weight"])
        if row["ml_portion_id"]:
            portion = portion_for(portions, row["ml_portion_id"], row["fdc_id"])
            volume = VOLUME_ML.get(portion["modifier"])
            if volume is None:
                raise ValueError(f"Unknown volume measure {portion['modifier']!r} for {row['id']}")
            entry["g_per_ml"] = number((Decimal(portion["gram_weight"]) / volume).quantize(Decimal("0.001")))
        output.append(entry)

    return {
        "dataset_version": DATASET_VERSION,
        "source": SOURCE,
        "nutrients": [{"key": key, "fdc_nutrient_id": nid} for key, nid in NUTRIENTS],
        "foods": output,
    }


def portion_for(portions, portion_id, fdc_id):
    portion = portions.get(portion_id)
    if portion is None or portion["fdc_id"] != fdc_id or Decimal(portion["amount"]) != 1:
        raise ValueError(f"FDC portion {portion_id} is not a single measure of food {fdc_id}")
    return portion


def render(library):
    return json.dumps(library, ensure_ascii=False, indent=1) + "\n"


def main():
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--fdc-dir", type=Path, default=SUBSET)
    parser.add_argument("--check", action="store_true", help="Fail if the committed JSON differs")
    args = parser.parse_args()
    text = render(build(args.fdc_dir))
    if args.check:
        if OUTPUT.read_text(encoding="utf-8") != text:
            print(f"{OUTPUT.name} is out of date", file=sys.stderr)
            raise SystemExit(1)
        return
    OUTPUT.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    main()
