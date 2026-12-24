"""Copies the Python packages that the boot drive's program needs and the workshop does not have, out of the Perecix Home
image that the drive is made from: the trials run with the very same ones. Prints their folder."""

import shutil
import sys

sys.path.insert(0, "/src")
from boot.drive import disk  # noqa: E402

IMAGE, FOLDER = "/work/perecix-home.img", "/tmp/packages"

with disk.opened(IMAGE, disk.partitions(IMAGE)[1]) as system:
    for name in ("yaml", "_yaml"):
        shutil.copytree(next(system.glob("opt/perecix-home/**/site-packages/" + name)), FOLDER + "/" + name)
print(FOLDER)
