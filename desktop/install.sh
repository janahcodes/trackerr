#!/bin/bash
# Lets Chrome start the Trackerr Mac helper. Run automatically by ./start.sh. Undo: desktop/uninstall.sh
set -e
[ "$(uname)" = Darwin ] || exit 0
cd "$(dirname "$0")"
here=$(pwd)
py=$(command -v python3) || { echo "Mac helper skipped: python3 not found"; exit 0; }
# Chrome starts programs with a short PATH, so point to this Mac's python3 directly.
printf '#!/bin/bash\nexec "%s" "%s/trackerr_host.py"\n' "$py" "$here" > .host
chmod +x .host
dir="$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts"
mkdir -p "$dir"
cat > "$dir/com.trackerr.helper.json" <<JSON
{
  "name": "com.trackerr.helper",
  "description": "Trackerr Mac helper",
  "path": "$here/.host",
  "type": "stdio",
  "allowed_origins": ["chrome-extension://biafhejkjppoafpclmdbjkfclhojmkhd/"]
}
JSON
echo "Mac helper ready (Chrome starts it when you leave Chrome during a session)"
