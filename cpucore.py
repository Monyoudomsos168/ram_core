"""
CPU stress tester — pegs CPU cores to 100% for benchmarking / thermal / load testing.

Usage:
    python cpucore.py                 # all cores, runs until Ctrl+C
    python cpucore.py -t 30           # all cores for 30 seconds
    python cpucore.py -w 4 -t 60      # 4 worker processes for 60 seconds

Press Ctrl+C at any time to stop early.
"""

import argparse
import multiprocessing as mp
import os
import time


def _burn(stop_at):
    """Tight loop doing real arithmetic to keep a core at 100%.

    stop_at: epoch time to stop, or None to run until the process is killed.
    """
    x = 0.0
    while stop_at is None or time.time() < stop_at:
        # A chunk of work between time checks so the check overhead is negligible.
        for i in range(1, 100000):
            x += i * i
            x %= 1_000_003
    return x


def main():
    cpu_count = os.cpu_count() or 1

    parser = argparse.ArgumentParser(description="Drive CPU usage to 100%.")
    parser.add_argument(
        "-w", "--workers", type=int, default=cpu_count,
        help=f"number of worker processes (default: {cpu_count}, one per logical core)",
    )
    parser.add_argument(
        "-t", "--time", type=float, default=None,
        help="duration in seconds (default: run until Ctrl+C)",
    )
    args = parser.parse_args()

    workers = max(1, args.workers)
    stop_at = time.time() + args.time if args.time else None

    msg = f"Spawning {workers} worker(s) across {cpu_count} logical core(s)"
    msg += f" for {args.time}s." if args.time else ". Press Ctrl+C to stop."
    print(msg)

    procs = [mp.Process(target=_burn, args=(stop_at,)) for _ in range(workers)]
    start = time.time()
    try:
        for p in procs:
            p.start()
        for p in procs:
            p.join()
    except KeyboardInterrupt:
        print("\nStopping...")
        for p in procs:
            p.terminate()
        for p in procs:
            p.join()
    finally:
        print(f"Done. Ran for {time.time() - start:.1f}s.")


if __name__ == "__main__":
    main()
