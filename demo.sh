#!/bin/bash
# Forkbox demo: template -> fork -> work -> hibernate -> wake ->
# break it -> rollback -> discard. Run where `vx` is signed in.
set -e
cd "$(dirname "$0")"
run() { echo; echo "\$ $*"; "$@"; }

run python3 forkbox.py template
run python3 forkbox.py fork task-1
run python3 forkbox.py exec task-1 cat /forkbox-marker.txt
run python3 forkbox.py exec task-1 sh -c 'echo work-in-progress > /work.txt; cat /work.txt'
run python3 forkbox.py hibernate task-1
run python3 forkbox.py wake task-1
run python3 forkbox.py exec task-1 cat /work.txt
run python3 forkbox.py exec task-1 sh -c 'echo BROKEN > /forkbox-marker.txt; rm /work.txt; cat /forkbox-marker.txt'
run python3 forkbox.py rollback task-1
run python3 forkbox.py exec task-1 cat /forkbox-marker.txt
run python3 forkbox.py list
run python3 forkbox.py discard task-1
echo
echo "Demo done: fork, hibernate, wake, rollback, discard — all on Virtax."
