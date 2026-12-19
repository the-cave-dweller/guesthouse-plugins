#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Score recorded counters without substituting simulated changes for actual grants."""
import argparse
import csv
from pathlib import Path
import sys

sys.path.insert(0, str(Path(__file__).resolve().parent / "bin"))
from controller import Policy, Sample


def score(rows):
    policy = Policy()
    count = 0
    for row in rows:
        if (row["run"], row["scope_gib"]) != ("direct", "16"):
            continue
        count += 1
        ms = round(float(row["seconds"]) * 1000)
        grant = int(row["driver_mib"])
        room = int(row["scope_free_mib"])
        backing = int(row["ram_file_mib"])
        # Model one VM, no peer or page-out veto. The trace does not contain
        # the host's admission answer. Discount grants still awaiting backing.
        room -= 4096 + max(0, grant - backing)
        sample = Sample.read(dict(
            seq=count, measured_ms=ms, uptime_s=ms // 1000, capacity_mib=16384,
            start_mib=8192, floor_mib=4096, limit_mib=16384, grant_mib=grant,
            growth_room_mib=max(0, room), available_mib=int(row["driver_free_mib"]),
            committed_mib=int(row["committed_mib"]), reclaim_mib=max(0, -room),
            host_busy=room < 0, peer_waiting=False, paging=False, can_grow=True,
            can_return=True), ms)
        delta = policy.decide(sample)
        if delta:
            policy.requested(delta, ms)
        yield row["seconds"], row["phase"], grant, delta


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("trace", type=Path, help="Live-RAM.csv from the native measurement archive")
    args = parser.parse_args()
    with args.trace.open(newline="") as trace:
        data = list(score(csv.DictReader(trace)))
    if not data:
        parser.error("No 16 GiB direct I/O samples")
    output = csv.writer(sys.stdout, lineterminator="\n")
    output.writerow(["seconds", "phase", "recorded_grant_mib", "policy_delta_mib"])
    output.writerows(data)
