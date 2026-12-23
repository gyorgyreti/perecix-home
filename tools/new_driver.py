"""A new device driver from the command line: the standard folder that runs on its own mock at once, and the
contributor tool's Check on a folder (docs/dev/new-device.md walks through the whole job).

    python -m tools.new_driver new acme_plug --name "Acme Wi-Fi plug" --transport wifi --kind-hu Aljzat \\
        --model "Acme P1 smart plug" --capability switch:outlet --capability power_meter
    python -m tools.new_driver check acme_plug

new:   writes drivers/<id>/ (refuses an existing folder). Its protocol.py and connection.py are placeholders that
       the mock speaks: the driver can be added as a simulated device and tried before the device's own protocol is
       written. A --capability is "type" or "type:device_class" from drivers/_core/catalog.json, or a JSON object
       for one with options (e.g. '{"type": "light", "color_modes": ["rgb", "color_temp"]}'); each --capability goes
       on channel 1 (edit models.json for more channels and models).
check: the Dev Tool's Check (devtool/python/check.py) on drivers/<id>/: the files, the strings, the imports, the
       driver on its mock, and whether protocol.py and connection.py are still the placeholders. Exit code 1 when
       a check fails.
"""

import argparse
import json
import sys
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEVTOOL = ROOT / "devtool" / "python"
for _path in (str(ROOT), str(DEVTOOL)):
    if _path not in sys.path:
        sys.path.insert(0, _path)

from drivers._core.schema import IOT_CLASSES, TRANSPORTS  # noqa: E402  (after the path above)


def capability(text):
    """--capability: "type", "type:device_class" or a JSON object -> a models.json capability."""
    text = text.strip()
    if text.startswith("{"):
        value = json.loads(text)
        if not isinstance(value, dict) or "type" not in value:
            raise argparse.ArgumentTypeError("a JSON capability is an object with a type")
        return value
    kind, _, device_class = text.partition(":")
    return {"type": kind, **({"device_class": device_class} if device_class else {})}


def descriptions(args):
    """The skeleton's manifest and models from the arguments."""
    manifest = {"id": args.id, "name": args.name, "version": 1, "transport": args.transport,
                "iot_class": args.iot_class, "platforms": ["darwin", "linux", "win32"], "requirements": [],
                "discovery": [], "pairing": ["confirm_device"], "quality": "draft"}
    models = {"models": [{"match": {"model": args.id}, "name": args.model or args.name,
                          "channels": [{"channel": 1, "capabilities": args.capability}]}]}
    return manifest, models


def new(args):
    import skeleton

    from drivers._core.catalog import default_catalog
    from drivers._core.schema import SchemaError, check_manifest, check_models
    folder = ROOT / "drivers" / args.id
    if folder.exists():
        print("drivers/%s already exists" % args.id, file=sys.stderr)
        return 1
    manifest, models = descriptions(args)
    try:
        check_manifest(manifest)
        check_models(models, default_catalog())
    except SchemaError as error:
        print("not valid: %s" % error, file=sys.stderr)
        return 1
    files = skeleton.make_folder(manifest, models, args.kind_hu)
    for path, text in files.items():
        target = folder / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_text(text, encoding="utf-8", newline="\n")
    print("drivers/%s: %s" % (args.id, ", ".join(sorted(files))))
    print("Try it on its mock:  python -m drivers.%s mock" % args.id)
    print("Next: docs/dev/new-device.md, step 3")
    return 0


def check(args):
    import check as devtool_check
    import package
    folder = ROOT / "drivers" / args.id
    if not (folder / "manifest.json").exists():
        print("there is no drivers/%s/manifest.json" % args.id, file=sys.stderr)
        return 1
    files = {path.relative_to(folder).as_posix(): path.read_text(encoding="utf-8") for path in folder.rglob("*")
             if path.is_file() and not package._skipped(path.relative_to(folder))}
    with tempfile.TemporaryDirectory() as base:  # the Check writes its copy there, never into the repository
        results = json.loads(devtool_check.check(args.id, json.dumps(files), base=base))
    failed = False
    for item in results:
        mark = "skipped" if item.get("skipped") else "ok" if item["ok"] else "FAILED"
        print("%-8s %s" % (item["id"], mark))
        for problem in item["problems"]:
            print("         - %s" % problem)
        failed = failed or not item["ok"]
    return 1 if failed else 0


def main(argv=None):
    parser = argparse.ArgumentParser(prog="python -m tools.new_driver", description=__doc__.splitlines()[0],
                                     formatter_class=argparse.RawDescriptionHelpFormatter, epilog=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)
    made = commands.add_parser("new", help="write a new driver folder that runs on its mock")
    made.add_argument("id", help="the driver id: lower-case letters, digits and _, from a letter (the folder's name)")
    made.add_argument("--name", required=True, help="its English name (manifest name), e.g. \"Acme Wi-Fi plug\"")
    made.add_argument("--transport", required=True, choices=TRANSPORTS)
    made.add_argument("--iot-class", default="local_polling", choices=IOT_CLASSES)
    made.add_argument("--kind-hu", required=True, help="the device kind in Hungarian, shown in the UI (strings.hu.json name), e.g. Aljzat")
    made.add_argument("--model", help="the first model's English name (default: --name)")
    made.add_argument("--capability", action="append", type=capability, required=True,
                      help="a capability on channel 1: type, type:device_class or a JSON object (repeat it)")
    checked = commands.add_parser("check", help="the Dev Tool's Check on drivers/<id>/")
    checked.add_argument("id")
    args = parser.parse_args(argv)
    return new(args) if args.command == "new" else check(args)


if __name__ == "__main__":
    sys.exit(main())
