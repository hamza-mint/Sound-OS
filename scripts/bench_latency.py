"""Measure per-stage and end-to-end Sound OS latency using time.perf_counter."""
import argparse
import csv
import os
import statistics
import sys
import time
from pathlib import Path

os.environ["SOUNDOS_DRY_RUN"] = "1"  # never execute destructive actions in benchmarks
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from stt import transcribe  # noqa: E402
from intent_parser import parse  # noqa: E402
from safety import check  # noqa: E402
from executor import execute  # noqa: E402


def percentile(values: list[float], p: float) -> float:
    s = sorted(values)
    idx = min(len(s) - 1, int(round((p / 100.0) * (len(s) - 1))))
    return s[idx]


def summarize(name: str, ms_list: list[float]) -> dict:
    return {
        "stage": name,
        "n": len(ms_list),
        "mean_ms": round(statistics.mean(ms_list), 2),
        "median_ms": round(statistics.median(ms_list), 2),
        "p95_ms": round(percentile(ms_list, 95), 2),
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("wav_path", help="Path to a 16kHz mono WAV file")
    ap.add_argument("-n", type=int, default=10, help="Number of repetitions")
    ap.add_argument("--out", default="results_latency.csv")
    args = ap.parse_args()

    timings = {"stt": [], "parser": [], "safety": [], "executor": [], "e2e": []}

    for _ in range(args.n):
        t0 = time.perf_counter()

        t_s = time.perf_counter()
        stt_out = transcribe(args.wav_path)
        timings["stt"].append((time.perf_counter() - t_s) * 1000)

        t_p = time.perf_counter()
        parsed = parse(stt_out["text"], lang=stt_out.get("lang"))
        timings["parser"].append((time.perf_counter() - t_p) * 1000)

        t_sf = time.perf_counter()
        saf = check({**parsed, "confidence": stt_out.get("confidence")})
        timings["safety"].append((time.perf_counter() - t_sf) * 1000)

        t_e = time.perf_counter()
        if saf["decision"] == "allow":
            execute(parsed)
        timings["executor"].append((time.perf_counter() - t_e) * 1000)

        timings["e2e"].append((time.perf_counter() - t0) * 1000)

    rows = [summarize(k, v) for k, v in timings.items()]
    with open(args.out, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["stage", "n", "mean_ms", "median_ms", "p95_ms"])
        w.writeheader()
        w.writerows(rows)

    for r in rows:
        print(f"{r['stage']:10} mean={r['mean_ms']:7.2f}ms  median={r['median_ms']:7.2f}ms  p95={r['p95_ms']:7.2f}ms")


if __name__ == "__main__":
    main()
