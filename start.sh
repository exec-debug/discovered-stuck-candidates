#!/bin/sh
# Mac/Linux: run ./start.sh to open the Stuck Candidates page. Keep the window open while you use it.
cd "$(dirname "$0")" || exit 1
exec python3 -m stuck_candidates serve
