#!/usr/bin/env python3
# SPDX-License-Identifier: GPL-2.0-or-later
"""Build the monitor by default. Explicitly select the experimental client."""
from pathlib import Path
import argparse
import shutil
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parent


def build(output, control=False):
    manifest = "control.toml" if control else "monitor.toml"
    name = "automatic-ram-control.zip" if control else "automatic-ram.zip"
    files = ["README.md", "LICENSE", "NOTICE", "bin/host", "bin/linux_ram.py"]
    if control:
        files += ["bin/controller.py", "PROTOCOL.md"]
    with tempfile.TemporaryDirectory() as tmp:
        stage = Path(tmp)
        (stage / "bin").mkdir()
        for rel in files:
            shutil.copy(ROOT / rel, stage / rel)
        shutil.copy(ROOT / manifest, stage / "plugin.toml")
        subprocess.run([sys.executable, "-B", ROOT.parent / "api1/pack.py",
                        stage, output / name], check=True)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="Directory for the new ZIP")
    parser.add_argument("--control", action="store_true",
                        help="Build only the client for hosts with memory permissions")
    args = parser.parse_args()
    build(args.output, args.control)
