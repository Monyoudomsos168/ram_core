"""Repeatedly allocate a random amount of RAM and hold it, in a loop.

Each cycle picks a random target between MIN_GB and MAX_GB (default 5-19 GB),
makes it resident, holds it for a few seconds, releases it, and repeats.

Usage:
    python ramcore.py              # loop forever, 5-19 GB, hold 5s
    python ramcore.py 8 16         # loop with random 8-16 GB
    python ramcore.py 8 16 10      # ... and hold each allocation 10s

The memory is written to (not just reserved) so it becomes resident and
shows up in Task Manager. Press Ctrl+C to stop.
"""

import sys
import time
import random
import ctypes


GB = 1024 ** 3
CHUNK = 256 * 1024 * 1024  # allocate in 256 MB chunks

MIN_GB = 5.0
MAX_GB = 19.0
HOLD_SECONDS = 5.0


def available_ram_bytes():
    """Return physically available RAM on Windows, or None if unknown."""
    class MEMORYSTATUSEX(ctypes.Structure):
        _fields_ = [
            ("dwLength", ctypes.c_ulong),
            ("dwMemoryLoad", ctypes.c_ulong),
            ("ullTotalPhys", ctypes.c_ulonglong),
            ("ullAvailPhys", ctypes.c_ulonglong),
            ("ullTotalPageFile", ctypes.c_ulonglong),
            ("ullAvailPageFile", ctypes.c_ulonglong),
            ("ullTotalVirtual", ctypes.c_ulonglong),
            ("ullAvailVirtual", ctypes.c_ulonglong),
            ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
        ]

    try:
        stat = MEMORYSTATUSEX()
        stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
        ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat))
        return stat.ullAvailPhys
    except (AttributeError, OSError):
        return None


def allocate(target_bytes):
    blocks = []
    allocated = 0
    while allocated < target_bytes:
        size = min(CHUNK, target_bytes - allocated)
        block = bytearray(size)
        # Touch every page so the OS actually backs it with physical memory.
        for i in range(0, size, 4096):
            block[i] = 1
        blocks.append(block)
        allocated += size
        print(f"\rAllocated {allocated / GB:6.2f} GB / {target_bytes / GB:.2f} GB",
              end="", flush=True)
    print()
    return blocks


def main():
    min_gb, max_gb, hold = MIN_GB, MAX_GB, HOLD_SECONDS
    try:
        if len(sys.argv) > 1:
            min_gb = float(sys.argv[1])
        if len(sys.argv) > 2:
            max_gb = float(sys.argv[2])
        if len(sys.argv) > 3:
            hold = float(sys.argv[3])
    except ValueError:
        print("Usage: python ramcore.py [min_gb] [max_gb] [hold_seconds]")
        sys.exit(1)

    if min_gb > max_gb:
        min_gb, max_gb = max_gb, min_gb

    print(f"Random RAM loop: {min_gb:.2f}-{max_gb:.2f} GB, "
          f"holding {hold:.1f}s each. Press Ctrl+C to stop.")

    cycle = 0
    try:
        while True:
            cycle += 1
            gb = random.uniform(min_gb, max_gb)
            target = int(gb * GB)

            avail = available_ram_bytes()
            if avail is not None and target > avail:
                print(f"[cycle {cycle}] Want {gb:.2f} GB but only "
                      f"{avail / GB:.2f} GB free; capping to fit.")
                target = int(avail * 0.95)

            print(f"[cycle {cycle}] Allocating {target / GB:.2f} GB...")
            try:
                blocks = allocate(target)
            except MemoryError:
                print("MemoryError: backing off this cycle.")
                blocks = []

            held = sum(len(b) for b in blocks)
            print(f"[cycle {cycle}] Holding {held / GB:.2f} GB for {hold:.1f}s...")
            time.sleep(hold)

            blocks.clear()
            print(f"[cycle {cycle}] Released.")
    except KeyboardInterrupt:
        print("\nStopped.")


if __name__ == "__main__":
    main()
