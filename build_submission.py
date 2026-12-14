"""Build the canonical JSONL submission from the expanded challenge dataset."""
import json
from pathlib import Path
from bot import compose

ROOT = Path(__file__).parent
DATA = ROOT / "dataset" / "expanded"

def read(path):
    with path.open(encoding="utf-8") as f:
        return json.load(f)

def main():
    pairs = read(DATA / "test_pairs.json")["pairs"]
    categories = {p.stem: read(p) for p in (DATA / "categories").glob("*.json")}
    merchants = {p.stem: read(p) for p in (DATA / "merchants").glob("*.json")}
    customers = {p.stem: read(p) for p in (DATA / "customers").glob("*.json")}
    triggers = {p.stem: read(p) for p in (DATA / "triggers").glob("*.json")}
    rows = []
    for pair in pairs:
        merchant = merchants[pair["merchant_id"]]
        trigger = triggers[pair["trigger_id"]]
        category = categories[merchant["category_slug"]]
        customer = customers.get(pair.get("customer_id"))
        rows.append({"test_id": pair["test_id"], **compose(category, merchant, trigger, customer)})
    out = ROOT / "submission.jsonl"
    out.write_text("".join(json.dumps(row, ensure_ascii=False) + "\n" for row in rows), encoding="utf-8")
    print(f"Wrote {len(rows)} canonical responses to {out.name}")

if __name__ == "__main__": main()
