"""Resolve a Deploy workshop on the daemon that will run it."""

import json
import os
import re
import subprocess


def unique(pairs):
    fields = dict(pairs)
    if len(fields) != len(pairs):
        raise ValueError("Duplicate Docker field")
    return fields


def pinned():
    return "HOME_WORKSHOP_ID" in os.environ or os.environ.get("PERECIX_BOOT_TAG", "").startswith(":deploy-")


def verified_image(docker):
    tag = os.environ.get("PERECIX_BOOT_TAG", "")
    image = os.environ.get("HOME_WORKSHOP_ID", "")
    if not re.fullmatch(":deploy-[0-9a-f]{32}", tag) or not re.fullmatch("sha256:[0-9a-f]{64}", image):
        raise ValueError("Invalid workshop identity")
    raw = subprocess.check_output([*docker, "image", "inspect", image], timeout=10)
    rows = json.loads(raw.decode("utf-8"), object_pairs_hook=unique)
    if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
        raise ValueError("Invalid workshop inspection")
    item = rows[0]
    tags = item.get("RepoTags")
    if (item.get("Id") != image or item.get("Os") != "linux" or item.get("Architecture") != "arm64"
            or not isinstance(tags, list) or not all(isinstance(t, str) for t in tags)
            or tags.count("perecix-boot/workshop" + tag) != 1):
        raise ValueError("Workshop mismatch")
    return image
