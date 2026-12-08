#!/usr/bin/env bash
# LAN mode: other devices on the local network can connect
exec "$(dirname "$0")/start_avaketab.sh" --lan "$@"
