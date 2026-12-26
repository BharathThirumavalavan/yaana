#!/bin/sh
# usage: run_tests.sh <python>; every test class at once, each with its own throwaway folders
out=$(mktemp -d)
for name in $(grep -oE "^class [A-Za-z]+" test_*.py | sed 's/\.py:class /./'); do
  ( "$1" -m unittest "$name" > "$out/$name" 2>&1; echo "exit $?" >> "$out/$name" ) &
done
wait
grep -h "^Ran" "$out"/* | awk '{ total += $2 } END { print total " tests" }'
for file in "$out"/*; do
  tail -1 "$file" | grep -qE "exit (0|5)" || { echo "== $(basename "$file")"; grep -vE "^\s*[~^]+\s*$" "$file" | cut -c1-500 | tail -40; }
done
