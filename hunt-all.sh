#!/usr/bin/env bash
# One entry point for every saved search set: HMO, flip and upsize.
#
#   bash hunt-all.sh              # run every criteria file
#   bash hunt-all.sh --json       # extra flags are passed to every run
#
# Each stream writes to its own report folder, so one run never overwrites
# another stream's report. The SQLite history in data/ is shared, so a listing
# found by two searches is only fetched once.
#
# The daily schedule is unchanged: .github/workflows/hunt.yml still runs only
# search_criteria.yaml.
set -eu
cd "$(dirname "$0")"

PYTHON="${PYTHON:-python3}"

run() {
  stream=$1
  file=$2
  shift 2
  printf '\n=== %s -> reports/%s ===\n' "$file" "$stream"
  "$PYTHON" -m rightmove hunt --criteria "$file" --out "reports/$stream" "$@"
}

# HMO: existing stock and houses to convert, in Merton, south London and
# Southend-on-Sea. Research and licensing notes: docs/hmo-search.md
run hmo criteria/hmo-merton-existing.yaml "$@"
run hmo criteria/hmo-merton-conversion.yaml "$@"
run hmo criteria/hmo-south-london-existing.yaml "$@"
run hmo criteria/hmo-south-london-conversion.yaml "$@"
run hmo criteria/hmo-southend-existing.yaml "$@"
run hmo criteria/hmo-southend-hospital.yaml "$@"

# Flip: tired stock to refurbish and resell. Research: docs/flip-search.md
run flip-london search_criteria_flip_london.yaml "$@"
run flip-southend search_criteria_flip_southend.yaml "$@"

# Upsize: 4-5 bed houses near Morden, up to 1.55m. Research: docs/upsize-1.5m.md
run upsize criteria/upsize/upsize-cheam.yaml "$@"
run upsize criteria/upsize/upsize-new-malden.yaml "$@"
run upsize criteria/upsize/upsize-carshalton.yaml "$@"
run upsize criteria/upsize/upsize-epsom.yaml "$@"
run upsize criteria/upsize/upsize-thames-ditton.yaml "$@"
