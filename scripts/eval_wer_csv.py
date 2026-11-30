"""Compute Word Error Rate (WER) per language & condition from a CSV using jiwer.

Input CSV columns: file,lang,condition,reference_transcript,hypothesis_transcript
"""
import argparse
import collections
import csv
import jiwer


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("input_csv", help="CSV with reference_transcript and hypothesis_transcript")
    ap.add_argument("--out", default="results_wer.csv")
    args = ap.parse_args()

    groups = collections.defaultdict(lambda: ([], []))
    with open(args.input_csv, encoding="utf-8") as f:
        for row in csv.DictReader(f):
            ref = row["reference_transcript"].strip()
            hyp = row["hypothesis_transcript"].strip()
            if not ref:  # skip silence-only rows
                continue
            key = (row["lang"].strip(), row.get("condition", "all").strip() or "all")
            groups[key][0].append(ref)
            groups[key][1].append(hyp)

    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f)
        w.writerow(["lang", "condition", "count", "wer_pct"])
        for (lang, cond), (refs, hyps) in sorted(groups.items()):
            score = jiwer.wer(refs, hyps) * 100.0
            w.writerow([lang, cond, len(refs), f"{score:.2f}"])
            print(f"{lang:4} {cond:10} n={len(refs):3}  WER={score:.2f}%")


if __name__ == "__main__":
    main()
