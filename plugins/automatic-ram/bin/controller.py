# SPDX-License-Identifier: GPL-2.0-or-later
"""Windows policy. The host must independently admit and confirm every move."""
from dataclasses import dataclass, fields
from linux_ram import MAX_START_MIB

BLOCK = 256
STEP = 2048
FRESH_MS = 2000
TIMEOUT_MS = 12000


def require(condition):
    if not condition:
        raise ValueError("Missing or inconsistent memory report")


def blocks(amount):
    return max(0, min(STEP, amount)) // BLOCK * BLOCK


@dataclass(frozen=True)
class Sample:
    seq: int
    measured_ms: int
    uptime_s: int
    capacity_mib: int
    start_mib: int
    floor_mib: int
    limit_mib: int
    grant_mib: int
    growth_room_mib: int
    available_mib: int
    committed_mib: int
    reclaim_mib: int
    host_busy: bool
    peer_waiting: bool
    paging: bool
    can_grow: bool
    can_return: bool

    @classmethod
    def read(cls, packet, now):
        values = {}
        for field in fields(cls):
            value = packet.get(field.name)
            require(type(value) is field.type and value >= 0)
            values[field.name] = value
        s = cls(**values)
        require(0 <= now - s.measured_ms <= FRESH_MS)
        require(4096 <= s.floor_mib <= s.grant_mib <= s.limit_mib <= s.capacity_mib)
        require(s.floor_mib <= s.start_mib <= min(s.limit_mib, MAX_START_MIB))
        require(s.available_mib <= s.grant_mib and s.committed_mib > 0)
        require(all(n % BLOCK == 0 for n in (s.start_mib, s.grant_mib, s.floor_mib)))
        return s


class Policy:
    def __init__(self):
        self.last = None
        self.quiet_since = None
        self.grow_after = self.trim_after = self.next_move = 0

    def decide(self, s):
        """Return a signed MiB delta. No spare space is counted twice."""
        prev, self.last = self.last, s
        now, grant = s.measured_ms, s.grant_mib
        burst = False
        if prev:
            # Discount memory we just gave back from the drop in free RAM.
            drop = prev.available_mib - s.available_mib - max(0, prev.grant_mib - grant)
            burst = s.committed_mib - prev.committed_mib >= 512 or drop >= 768
        pressure = s.host_busy or s.peer_waiting or s.reclaim_mib > 0
        if pressure:
            self.grow_after = now + 20000
        keep = max(1024, min(4096, grant // 8))
        busy = burst or s.paging or s.available_mib < keep or s.committed_mib + 512 > grant
        if busy:
            self.trim_after = now + 30000
        if pressure or busy or s.uptime_s < 60 or not s.can_return:
            self.quiet_since = None
        if now < self.next_move:
            return 0

        # Reclaim only the spare part above both the working set and commit.
        spare = blocks(min(grant - s.floor_mib, grant - s.committed_mib - 512,
                           s.available_mib - keep))
        if pressure:
            if busy or not s.can_return:
                return 0
            amount = blocks(max(512, s.reclaim_mib + BLOCK - 1))
            return -min(amount, spare)

        if s.uptime_s < 60:
            return 0
        if busy:
            if not s.can_grow or now < self.grow_after:
                return 0
            want = max(512, keep * 2 - s.available_mib, s.committed_mib + keep - grant)
            if burst:
                want = STEP
            elif s.paging:
                want = 512
            return blocks(min(want, s.growth_room_mib, s.limit_mib - grant))

        if not s.can_return or now < self.trim_after or spare < 512:
            self.quiet_since = None
            return 0
        if self.quiet_since is None:
            self.quiet_since = now
        if now - self.quiet_since < 10000:
            return 0
        # Leave a buffer so that a quiet desktop does not oscillate.
        return -min(blocks(max(512, grant // 16)), spare - BLOCK)

    def requested(self, delta, now):
        self.quiet_since = None
        self.next_move = now + 1000
        if delta > 0:
            self.grow_after = max(self.grow_after, now + 5000)
        self.trim_after = now + (20000 if delta < 0 else 30000)


class Controller:
    """Bind one stream to one approved Windows boot and one outstanding request."""
    def __init__(self, boot, now):
        require(type(boot) is str and 0 < len(boot) <= 128)
        self.boot = boot
        self.policy = Policy()
        self.serial = 2
        self.deadline = now + TIMEOUT_MS
        self.pending = self.expected = self.last = None

    def answer(self, packet, now):
        require(now < self.deadline and self.pending is not None)
        require(type(packet.get("id")) is int and packet["id"] == self.serial)
        require(packet.get("boot") == self.boot and type(packet.get("ok")) is bool)
        delta, self.pending = self.pending, None
        if not packet["ok"]:
            self.policy.next_move = now + 10000
            return
        accepted = packet.get("accepted_mib")
        require(type(accepted) is int and accepted % BLOCK == 0)
        require(accepted * delta > 0 and abs(accepted) <= abs(delta))
        self.expected = self.last.grant_mib + accepted
        # An answer alone never advances the current grant or its backing.

    def sample(self, packet, now):
        require(now < self.deadline and packet.get("boot") == self.boot)
        require(packet.get("active") is True)
        s = Sample.read(packet, now)
        if self.last:
            require(s.seq > self.last.seq and s.measured_ms > self.last.measured_ms)
            require(s.start_mib == self.last.start_mib and s.uptime_s >= self.last.uptime_s)
        previous, self.last = self.last, s
        if self.pending is not None:
            # The host answers before changing the grant.
            require(s.grant_mib == previous.grant_mib)
            return None
        if self.expected is not None:
            if s.grant_mib != self.expected:
                require(s.grant_mib == previous.grant_mib)
                return None
            self.expected = None
        elif previous:
            require(s.grant_mib == previous.grant_mib)
        self.deadline = now + TIMEOUT_MS
        delta = self.policy.decide(s)
        if not delta:
            return None
        self.policy.requested(delta, now)
        self.pending = delta
        self.serial += 1
        return dict(t="memory-request", id=self.serial, boot=self.boot, seq=s.seq,
                    delta_mib=delta, expires_ms=s.measured_ms + FRESH_MS)
