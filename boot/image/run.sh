#!/bin/sh
# Starts the home's own controller, which runs the central too. Its id was made at the first start (tools/home_machine.py).
set -eu
config=/var/lib/perecix-home/config.json
python=/opt/perecix-home/venv/bin/python
id=$("$python" -c 'import json, sys; print(json.load(open(sys.argv[1]))["central_edge_id"])' "$config")
exec "$python" edge.py --config "$config" --id "$id"
