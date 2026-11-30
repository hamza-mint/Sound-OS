"""Compute intent accuracy per language & condition from a CSV.

Input CSV columns: file,lang,condition,expected_intent,predicted_intent
"""
import argparse
import collections
import csv


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input_csv", help="CSV with expected_intent and predicted_intent")
    ap.add_argument("--out", default="results_accuracy.csv")
    args = ap.parse_args()

    counts = collections.defaultdict(lambda: [0, 0])  # [correct, total]
    with open(args.input_csv, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            key = (row["lang"].strip(), row.get("condition", "all").strip() or "all")
            counts[key][1] += 1
            if row["expected_intent"].strip() == row["predicted_intent"].strip():
                counts[key][0] += 1

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["lang", "condition", "correct", "total", "accuracy_pct"])
        for (lang, cond), (ok, tot) in sorted(counts.items()):
            acc = (100.0 * ok / tot) if tot else 0.0
            w.writerow([lang, cond, ok, tot, f"{acc:.2f}"])
            print(f"{lang:4} {cond:10} {ok}/{tot}  accuracy={acc:.2f}%")


if __name__ == "__main__":
    main()
