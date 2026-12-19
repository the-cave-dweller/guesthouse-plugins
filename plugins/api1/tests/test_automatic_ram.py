# SPDX-License-Identifier: GPL-2.0-or-later
"""Policy checks and wire tests for both Automatic RAM ZIPs."""
from contextlib import contextmanager
import itertools
import json
import os
from pathlib import Path
import socket
import subprocess
import sys
import tempfile
import time
import tomllib
import unittest
import zipfile

ROOT = Path(__file__).resolve().parents[2] / "automatic-ram"
sys.path.insert(0, str(ROOT / "bin"))
from controller import Controller, Policy, Sample
from linux_ram import capacity_bytes, estimate, estimate_bytes, MIB
sys.path.pop(0)

PERMISSIONS = ["events", "memory-start", "memory-status", "memory-request"]


def reading(ms=1000, **changes):
    packet = dict(t="memory-status", boot="a", active=True, seq=ms, measured_ms=ms,
                  uptime_s=90, capacity_mib=16384, start_mib=8192, floor_mib=4096,
                  limit_mib=16384, grant_mib=8192, growth_room_mib=4096,
                  available_mib=4096, committed_mib=3584, reclaim_mib=0, host_busy=False,
                  peer_waiting=False, paging=False, can_grow=True, can_return=True)
    return {**packet, **changes}


def decide(policy, ms, **changes):
    return policy.decide(Sample.read(reading(ms, **changes), ms))


class Sizing(unittest.TestCase):
    def test_half_and_minimum(self):
        for total in (16, 24, 31, 32, 33, 34, 48, 64, 96, 128, 512, 1024):
            self.assertEqual(estimate(total * 1024, total * 1024), min(total // 2, 16) * 1024)
        self.assertEqual(estimate(1024 * 1024, 24 * 1024), 6144)
        self.assertIsNone(estimate(16384, 7000))
        self.assertEqual(estimate(16384, 9216), 5120)
        self.assertEqual(estimate(10240, 9216), 4096)
        self.assertIsNone(estimate(8192, 7500))
        self.assertEqual(estimate(15872, 15872), 7168)

    def test_reserve_is_not_rounded_down_to_mib_before_admission(self):
        self.assertIsNone(estimate(16385, 8192))
        self.assertEqual(estimate(16385, 9216), 4096)
        for size in (16, 32, 48, 64):
            total = size * 1024 * MIB + 4096
            free = total // 4 + 8 * 1024 * MIB
            self.assertEqual(estimate_bytes(total, free), 8192)
            self.assertEqual(estimate_bytes(total, free - 1), 7168)

    def test_nested_limit_and_usage(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            (root / "self").mkdir()
            (root / "self/cgroup").write_text("0::/parent/leaf\n")
            (root / "meminfo").write_text("MemTotal: 67108864 kB\nMemAvailable: 41943040 kB\nSwapFree: 99999999 kB\n")
            leaf = root / "parent/leaf"
            leaf.mkdir(parents=True)
            (root / "cgroup.controllers").touch()
            (leaf / "memory.max").write_text("max")
            (leaf.parent / "memory.max").write_text(str(16384 * MIB))
            (leaf.parent / "memory.current").write_text(str(6144 * MIB))
            self.assertEqual(capacity_bytes(root, root), (16384 * MIB, 10240 * MIB))
            (leaf / "memory.max").write_text(str(12288 * MIB))
            (leaf / "memory.current").write_text(str(2048 * MIB))
            (leaf.parent / "memory.current").write_text(str(15360 * MIB))
            self.assertEqual(capacity_bytes(root, root), (12288 * MIB, 1024 * MIB))
            (leaf / "memory.current").write_text("-1")
            with self.assertRaises(ValueError):
                capacity_bytes(root, root)


class Decisions(unittest.TestCase):
    def test_demand_and_host_veto(self):
        self.assertEqual(decide(Policy(), 1000, available_mib=256, committed_mib=9216), 2048)
        self.assertEqual(decide(Policy(), 1000, available_mib=256, growth_room_mib=600), 512)
        for args in (dict(uptime_s=59), dict(peer_waiting=True), dict(host_busy=True),
                     dict(can_grow=False), dict(limit_mib=8192), dict(growth_room_mib=255)):
            self.assertEqual(decide(Policy(), 1000, available_mib=256, **args), 0)

    def test_large_host_can_exceed_its_initial_cap_after_boot(self):
        vm = dict(capacity_mib=1048576, limit_mib=1048576, start_mib=16384,
                  grant_mib=32768, available_mib=512, committed_mib=33792)
        self.assertEqual(decide(Policy(), 1000, **vm), 2048)
        self.assertEqual(decide(Policy(), 1000, **{**vm, "grant_mib": 16384, "committed_mib": 17408}), 2048)
        for start in (17408, 24576, 32768, 524288):
            with self.assertRaises(ValueError):
                decide(Policy(), 1000, **{**vm, "start_mib": start, "grant_mib": start})

    def test_fast_return_and_cooldown(self):
        policy = Policy()
        policy.requested(1024, 0)
        self.assertEqual(decide(policy, 1000, reclaim_mib=2048), -2048)
        self.assertEqual(decide(policy, 2000, available_mib=100), 0)
        self.assertGreater(decide(policy, 21000, available_mib=100), 0)

    def test_do_not_cut_active_pages(self):
        for args in (dict(paging=True), dict(can_return=False), dict(committed_mib=7800),
                     dict(available_mib=700), dict(floor_mib=8192)):
            self.assertEqual(decide(Policy(), 1000, reclaim_mib=2048, **args), 0)
        p = Policy()
        decide(p, 1000)
        self.assertEqual(decide(p, 2000, reclaim_mib=2048, committed_mib=4500), 0)

    def test_idle_below_half_is_gradual(self):
        p = Policy()
        self.assertEqual([decide(p, ms) for ms in (0, 5000, 10000)], [0, 0, -512])
        p.requested(-512, 10000)
        for ms in (15000, 20000, 25000):
            self.assertEqual(decide(p, ms, grant_mib=7680), 0)
        self.assertEqual(decide(p, 30000, grant_mib=7680), 0)
        self.assertLess(decide(p, 40000, grant_mib=7680), 0)

    def test_capacity_sweep(self):
        for gib, free, room, pressure in itertools.product(
                range(12, 257, 4), (0, 255, 1024, 4096, 6144), (0, 255, 1024, 8192), (0, 3000)):
            total = gib * 1024
            for grant in (total // 2, total - 256):
                delta = decide(Policy(), 1000, grant_mib=grant, start_mib=min(total // 2, 16384),
                               capacity_mib=total, limit_mib=total, available_mib=free,
                               growth_room_mib=room, reclaim_mib=pressure)
                self.assertEqual(delta % 256, 0)
                self.assertLessEqual(abs(delta), 2048)
                self.assertLessEqual(delta, 0 if pressure else room)
                self.assertTrue(4096 <= grant + delta <= total)
                if delta < 0:
                    self.assertGreaterEqual(free + delta, 1024)

    def test_untrusted_samples(self):
        for args in (dict(active=False), dict(boot="b"), dict(available_mib=8193),
                     dict(can_return=1), dict(paging=None), dict(committed_mib=0),
                     dict(limit_mib=20000), dict(measured_ms=3001), dict(seq=True)):
            with self.assertRaises(ValueError, msg=str(args)):
                Controller("a", 0).sample(reading(**args), 1000)
        with self.assertRaises(ValueError):
            Controller("a", 0).sample(reading(), 3001)
        c = Controller("a", 0)
        c.sample(reading(), 1000)
        with self.assertRaises(ValueError):
            c.sample(reading(2000, seq=1000), 2000)

    def test_unexpected_grant_stops_policy(self):
        c = Controller("a", 0)
        c.sample(reading(1000), 1000)
        with self.assertRaises(ValueError):
            c.sample(reading(2000, grant_mib=7680), 2000)

    def test_one_outstanding_change_and_partial_approval(self):
        c = Controller("a", 0)
        r = c.sample(reading(1000, available_mib=0), 1000)
        self.assertEqual((r["id"], r["delta_mib"], r["expires_ms"]), (3, 2048, 3000))
        self.assertIsNone(c.sample(reading(2000, available_mib=0), 2000))
        c.answer(dict(id=3, ok=True, boot="a", accepted_mib=512), 2100)
        self.assertIsNone(c.sample(reading(7000, available_mib=0), 7000))
        self.assertEqual(c.last.grant_mib, 8192)
        r = c.sample(reading(8000, grant_mib=8704, available_mib=0), 8000)
        self.assertEqual(r["id"], 4)

    def test_denied_stale_or_unconfirmed(self):
        for bad in (dict(boot="old"), dict(id=4), dict(accepted_mib=2560),
                    dict(accepted_mib=-256), dict(accepted_mib=True)):
            c = Controller("a", 0)
            c.sample(reading(1000, available_mib=0), 1000)
            with self.assertRaises(ValueError):
                c.answer({**dict(id=3, ok=True, boot="a", accepted_mib=512), **bad}, 1100)
        c = Controller("a", 0)
        c.sample(reading(1000, available_mib=0), 1000)
        c.answer(dict(id=3, ok=False, boot="a"), 1100)
        self.assertIsNone(c.sample(reading(10000, available_mib=0), 10000))
        self.assertIsNotNone(c.sample(reading(12000, available_mib=0), 12000))
        c.answer(dict(id=4, ok=True, boot="a", accepted_mib=512), 12100)
        self.assertIsNone(c.sample(reading(20000, available_mib=0), 20000))
        with self.assertRaises(ValueError):
            c.sample(reading(24000, available_mib=0), 24000)


def send(sock, **packet):
    sock.sendall(json.dumps(packet).encode())


def read(sock):
    return json.loads(sock.recv(65536))


class Packages(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        tmp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(tmp.cleanup)
        cls.root = Path(tmp.name)
        for control in (False, True):
            out = cls.root / ("control" if control else "monitor")
            cmd = [sys.executable, "-B", ROOT / "build.py", out]
            subprocess.run(cmd + (["--control"] if control else []), check=True, stdout=subprocess.PIPE)
            with zipfile.ZipFile(next(out.glob("*.zip"))) as z:
                assert z.testzip() is None
                assert z.getinfo("automatic-ram/bin/host").external_attr >> 16 & 0o100
                z.extractall(out)
            (out / "automatic-ram/bin/host").chmod(0o755)

    def test_package_separation(self):
        for variant in ("monitor", "control"):
            folder = self.root / variant / "automatic-ram"
            cfg = tomllib.loads((folder / "plugin.toml").read_text())
            self.assertEqual(cfg["targets"], ["windows"])
            self.assertEqual(cfg["id"], "automatic-ram")
            self.assertEqual((folder / "bin/controller.py").exists(), variant == "control")
            if variant == "monitor":
                self.assertEqual(cfg["capabilities"], ["events"])
                self.assertNotIn("memory_start", cfg)
            else:
                self.assertEqual(cfg["capabilities"], PERMISSIONS)
                self.assertEqual(cfg["memory_start"]["live_targets"], ["windows"])
                self.assertEqual(cfg["memory_start"]["initial_percent"], 50)
                self.assertEqual(cfg["memory_start"]["max_initial_mib"], 16384)
                self.assertFalse(cfg["setting"][0]["default"])

    @contextmanager
    def session(self, guest="windows", variant="control", enabled=True, permissions=PERMISSIONS):
        with tempfile.TemporaryDirectory() as tmp, socket.socket(socket.AF_UNIX, socket.SOCK_SEQPACKET) as server:
            path = tmp + "/socket"
            server.bind(path)
            server.listen()
            server.settimeout(5)
            env = dict(os.environ, GUESTHOUSE_MACHINE="guest", GUESTHOUSE_PLUGIN_SOCKET=path)
            proc = subprocess.Popen([self.root / variant / "automatic-ram/bin/host"], env=env)
            try:
                with server.accept()[0] as sock:
                    sock.settimeout(4)
                    self.assertEqual(read(sock), dict(t="hello", v=1, plugin="automatic-ram"))
                    send(sock, t="hello", v=1, plugin="automatic-ram", machine=dict(id="guest", os=guest),
                         granted=permissions, settings=dict(automatic_ram=enabled))
                    self.assertEqual(read(sock)["t"], "subscribe")
                    send(sock, t="answer", id=1, ok=True)
                    yield sock
                self.assertEqual(proc.wait(timeout=4), 0)
            finally:
                if proc.poll() is None:
                    proc.kill()
                    proc.wait()

    def test_api1_never_requests_memory(self):
        for permissions in (["events"], PERMISSIONS):
            with self.session("windows", "monitor", permissions=permissions) as s:
                row = read(s)
                self.assertEqual(row["t"], "status")
                self.assertIn("Read only", row["text"])
                send(s, t="event", kind="stopping")
                self.assertEqual(s.recv(65536), b"")

    def test_disabled_or_unavailable(self):
        for args in (dict(enabled=False), dict(permissions=["events"])):
            with self.session(**args) as s:
                self.assertEqual(read(s)["t"], "status")
                self.assertEqual(s.recv(65536), b"")

    def test_restricted_windows_never_send_live_requests(self):
        for caps in (PERMISSIONS[:-1], PERMISSIONS):
            with self.session(permissions=caps) as s:
                self.assertEqual(read(s), dict(t="memory-status", id=2, subscribe=caps == PERMISSIONS))
                send(s, t="answer", id=2, ok=True, active=True, boot="a", live=caps != PERMISSIONS, start_mib=8192)
                self.assertIn("Live changes are off", read(s)["text"])
                self.assertEqual(s.recv(65536), b"")

    def test_windows_wire_and_shutdown(self):
        for stop in (dict(t="revoked", capability="memory-request"),
                     dict(t="event", kind="guest-restarting"), dict(t="event", kind="qemu-replaced"),
                     dict(t="settings", settings={"automatic_ram": False})):
            with self.session() as s:
                self.assertEqual(read(s), dict(t="memory-status", id=2, subscribe=True))
                send(s, t="answer", id=2, ok=True, active=True, boot="a", live=True, start_mib=8192)
                self.assertEqual(read(s)["t"], "status")
                ms = time.monotonic_ns() // 1_000_000
                send(s, **reading(ms, reclaim_mib=2048, backed_mib=7936))
                self.assertEqual(read(s), dict(t="memory-request", id=3, boot="a", seq=ms,
                                               delta_mib=-2048, expires_ms=ms + 2000))
                label = read(s)["text"]
                self.assertIn("grant 8192", label)
                self.assertIn("Backing 7936", label)
                send(s, t="answer", id=3, boot="a", ok=True, accepted_mib=-1024)
                send(s, **stop)
                if stop["t"] != "revoked":
                    self.assertEqual(read(s)["t"], "status")
                self.assertEqual(s.recv(65536), b"")


if __name__ == "__main__":
    unittest.main()
