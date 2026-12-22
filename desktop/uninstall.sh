#!/bin/bash
# Removes the Mac helper from Chrome.
rm -f "$HOME/Library/Application Support/Google/Chrome/NativeMessagingHosts/com.trackerr.helper.json" "$(dirname "$0")/.host"
echo "Mac helper removed"
