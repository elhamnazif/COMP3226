"""Restart Juice Shop (wipes accounts/orders, restores stock) and the proxy."""

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def main():
    compose = ["docker", "compose", "--project-directory", str(ROOT)]
    subprocess.run(compose + ["restart"], check=True)
    sys.exit(subprocess.call([sys.executable, str(ROOT / "target" / "check_testbed.py"),
                              "--wait", "60"]))


if __name__ == "__main__":
    main()
