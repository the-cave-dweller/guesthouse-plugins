# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only estimate for the plugin process's visible Linux memory scope."""
from pathlib import Path

MIB = 1024 * 1024
GIB = 1024  # MiB
MAX_START_MIB = 16 * GIB


def capacity(proc=Path("/proc"), groups=Path("/sys/fs/cgroup")):
    info = {}
    for line in (proc / "meminfo").read_text().splitlines():
        name, _, value = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            n, unit = value.split()
            if unit != "kB":
                raise ValueError("Unexpected memory unit")
            info[name] = int(n) // 1024
    total, free = info["MemTotal"], info["MemAvailable"]
    if not 0 <= free <= total or not total:
        raise ValueError("Invalid memory counters")

    # A higher ancestor may have less space even when this leaf says max.
    lines = (proc / "self/cgroup").read_text().splitlines()
    paths = [line[3:] for line in lines if line.startswith("0::")]
    if len(paths) != 1 or not paths[0].startswith("/") or ".." in paths[0].split("/"):
        raise ValueError("Unknown memory scope")
    group = groups / paths[0].lstrip("/")
    while True:
        try:
            raw = (group / "memory.max").read_text().strip()
        except FileNotFoundError:
            # The root of a unified hierarchy normally has no memory.max.
            if group != groups or not (group / "cgroup.controllers").is_file():
                raise
            break
        if raw != "max":
            limit = int(raw)
            used = int((group / "memory.current").read_text())
            if limit <= 0 or used < 0:
                raise ValueError("Invalid cgroup limit")
            total = min(total, limit // MIB)
            free = min(free, max(0, limit - used) // MIB)
        if group == groups:
            break
        group = group.parent
    return total, free


def target_mib(total):
    return min(total // (2 * GIB) * GIB, MAX_START_MIB)


def estimate(total, free):
    # A rough next-start target. The host alone knows the actual launch offer.
    floor = 4096
    target = max(floor, target_mib(total))
    # Assume one Windows guest. Keep a desktop allowance and 2 GiB for GPU I/O.
    offer = total - 2048 - max(6144, min(16384, total // 4))
    if offer < floor and total >= floor + 3072 + 2048:
        offer = floor
    reserve = max(4096, min(18432, total // 4))
    budget = min(target, free - reserve, offer)
    return budget // GIB * GIB if budget >= floor else None


def report():
    try:
        total, free = capacity()
    except (OSError, ValueError, KeyError):
        return "warn", "Read only. Linux memory limits unavailable."
    guess = estimate(total, free)
    label = f"Start estimate now {guess // GIB} GiB" if guess else "Limited headroom for another start"
    text = (f"Read only. Linux scope {total} MiB, {free} MiB available. "
            f"Startup target {target_mib(total) // GIB} GiB. {label}.")
    return "ok" if guess else "warn", text
