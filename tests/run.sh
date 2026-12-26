#!/bin/sh
# usage: tests/run.sh <python>; every test class at once, each with its own throwaway folders
cd "$(dirname "$0")/.." || exit 1
out=$(mktemp -d)
for name in $(grep -oE "^class [A-Za-z]+" tests/test_*.py | sed 's/\r//; s/\//./; s/\.py:class /./'); do
  ( "${1:-python}" -m unittest "$name" > "$out/$name" 2>&1; echo "exit $?" >> "$out/$name" ) &
done
wait
grep -h "^Ran" "$out"/* | awk '{ total += $2 } END { print total " tests" }'
failed=0
for file in "$out"/*; do
  tail -1 "$file" | grep -qE "exit (0|5)" && continue
  failed=1
  echo "== $(basename "$file")"
  grep -vE "^\s*[~^]+\s*$" "$file" | cut -c1-500 | tail -40
done
rm -r "$out"
exit $failed
