"""Generate report-ready matplotlib PNG charts from accuracy & latency CSVs."""
import argparse
import csv
import matplotlib.pyplot as plt


def plot_accuracy(acc_csv: str, out_png: str):
    labels, values = [], []
    with open(acc_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            labels.append(f"{r['lang']}-{r['condition']}")
            values.append(float(r["accuracy_pct"]))

    plt.figure(figsize=(7, 4))
    plt.bar(labels, values, color="#2563eb")
    plt.axhline(85, color="#dc2626", linestyle="--", label="Target (85%)")
    plt.ylim(0, 105)
    plt.ylabel("Intent Accuracy (%)")
    plt.title("Sound OS - Intent Accuracy by Language & Condition")
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_png, dpi=150)
    plt.close()


def plot_latency(lat_csv: str, out_png: str):
    stages, means, p95s = [], [], []
    with open(lat_csv, encoding="utf-8") as f:
        for r in csv.DictReader(f):
            stages.append(r["stage"])
            means.append(float(r["mean_ms"]))
            p95s.append(float(r["p95_ms"]))

    x = range(len(stages))
    plt.figure(figsize=(7, 4))
    plt.bar([i - 0.18 for i in x], means, width=0.36, label="Mean (ms)", color="#0ea5e9")
    plt.bar([i + 0.18 for i in x], p95s, width=0.36, label="p95 (ms)", color="#f59e0b")
    plt.axhline(3000, color="#dc2626", linestyle="--", label="Target (3000 ms)")
    plt.xticks(list(x), stages)
    plt.ylabel("Latency (ms)")
    plt.title("Sound OS - Pipeline Stage Latency")
    plt.legend()
    plt.tight_layout()
    plt.savefig(out_png, dpi=150)
    plt.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--acc", default="results_accuracy.csv")
    ap.add_argument("--lat", default="results_latency.csv")
    ap.add_argument("--acc-out", default="chart_accuracy.png")
    ap.add_argument("--lat-out", default="chart_latency.png")
    args = ap.parse_args()

    plot_accuracy(args.acc, args.acc_out)
    plot_latency(args.lat, args.lat_out)
    print(f"Saved {args.acc_out} and {args.lat_out}")


if __name__ == "__main__":
    main()
