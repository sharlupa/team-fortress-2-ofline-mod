#!/bin/sh
set -eu
cd -- "$(dirname -- "$0")"
exec python3 -m offline_casual gui --auto-play
