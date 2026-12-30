# Inside the disposable clone only. The stick supplies its own candidate.
set -eu
cd /opt/perecix-home/app
stage=/opt/trial-controllers
if [ "$1" = seed ]; then
  install -d -m 700 -o perecix -g perecix /var/lib/perecix-home
  cp "$stage/release_keys.json" controller/release_keys.json
  cp VERSION /opt/trial-base
fi
base=$(cat /opt/trial-base)
mode=$1
shift
set -- "$base" "$@"
run() {
  setpriv --reuid=perecix --regid=perecix --clear-groups ../venv/bin/python -B -c "$@"
}
for version in "$@"; do
  if [ "$mode" = seed ]; then
    run 'import sys; from boot.update.offline import receive; receive(*sys.argv[1:])' "$stage" "$version"
  fi
  run 'import sys; from controller import release_signature as sig; from server.controller_store import lookup; lookup("/var/lib/perecix-home", sig.load_keys(), sys.argv[1])' "$version"
done
