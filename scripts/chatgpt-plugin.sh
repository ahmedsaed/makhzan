#!/usr/bin/env bash
# Build the ChatGPT plugin ZIP for platform.openai.com/plugins (docs/mcp.md,
# "Claude's and ChatGPT's directories"): apps/api/app/mcp/chatgpt-plugin/ with
# the demo video's URL filled in, its files at the ZIP's root.
#
#   ./scripts/chatgpt-plugin.sh https://youtu.be/...   # writes dist/makhzan-chatgpt-plugin.zip
set -euo pipefail
cd "$(dirname "$0")/.."

demo="${1:-}"
case "$demo" in
  https://*) ;;
  *) echo "usage: $0 <https URL of the demo recording reviewers can open>" >&2; exit 1 ;;
esac

src=apps/api/app/mcp/chatgpt-plugin
out=dist/makhzan-chatgpt-plugin.zip
work="$(mktemp -d)"
trap 'rm -rf "$work"' EXIT

cp -R "$src"/. "$work"/
python3 - "$work/plugin.json" "$demo" <<'PY'
import json, sys
path, demo = sys.argv[1], sys.argv[2]
manifest = json.load(open(path))
manifest["extensions"]["com.openai"]["review"]["demo_recording_url"] = demo
json.dump(manifest, open(path, "w"), indent=2, ensure_ascii=False)
PY
python3 -m json.tool "$work/mcp.json" >/dev/null

mkdir -p dist
rm -f "$out"
(cd "$work" && python3 -m zipfile -c "$OLDPWD/$out" plugin.json mcp.json assets)
echo "$out"
python3 -m zipfile -l "$out"
