# SPDX-License-Identifier: GPL-2.0-or-later
"""Read-only estimate for the plugin process's visible Linux memory scope."""
from pathlib import Path

MIB = 1024 * 1024
GIB = 1024  # MiB
GIB_BYTES = GIB * MIB
MAX_START_MIB = 16 * GIB


def capacity_bytes(proc=Path("/proc"), groups=Path("/sys/fs/cgroup")):
    info = {}
    for line in (proc / "meminfo").read_text().splitlines():
        name, _, value = line.partition(":")
        if name in ("MemTotal", "MemAvailable"):
            n, unit = value.split()
            if unit != "kB":
                raise ValueError("Unexpected memory unit")
            info[name] = int(n) * 1024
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
            total = min(total, limit)
            free = min(free, max(0, limit - used))
        if group == groups:
            break
        group = group.parent
    return total, free


def target_mib(total):
    return min(total // (2 * GIB) * GIB, MAX_START_MIB)


def estimate_bytes(total, free):
    """Return whole GiB in MiB. Keep the Linux margin in bytes until admission."""
    if not 0 <= free <= total:
        return None
    target = max(4, target_mib(total // MIB) // GIB)
    # Use the native offer for one Windows guest. Only the host can account for peers.
    desktop = max(6 * GIB_BYTES, min(16 * GIB_BYTES, total // 4))
    offer = (total - 2 * GIB_BYTES - desktop) // GIB_BYTES
    if offer < 4 and total >= 9 * GIB_BYTES:
        offer = 4
    reserve = max(4 * GIB_BYTES, min(18 * GIB_BYTES, total // 4))
    budget = min(target, (free - reserve) // GIB_BYTES, offer)
    return budget * GIB if budget >= 4 else None


def estimate(total, free):
    return estimate_bytes(total * MIB, free * MIB)


def report():
    try:
        total_bytes, free_bytes = capacity_bytes()
    except (OSError, ValueError, KeyError):
        return "warn", "Read only. Linux memory limits unavailable."
    guess = estimate_bytes(total_bytes, free_bytes)
    total, free = total_bytes // MIB, free_bytes // MIB
    label = f"Start estimate now {guess // GIB} GiB" if guess else "Limited headroom for another start"
    text = (f"Read only. Linux scope {total} MiB, {free} MiB available. "
            f"Startup target {target_mib(total) // GIB} GiB. {label}.")
    return "ok" if guess else "warn", text
