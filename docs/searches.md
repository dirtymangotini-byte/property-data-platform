# Saved searches: HMO, flip and upsize

Three sets of ready-to-run searches live in this repository. Each set has its
own criteria files and its own research note. They all use the same command and
the same database, so one tool covers all three.

## Run all of them

```bash
bash hunt-all.sh
```

That runs every criteria file once and writes one report folder per stream:
`reports/hmo/`, `reports/flip-london/`, `reports/flip-southend/` and
`reports/upsize/`. Extra flags are passed to every run, for example
`bash hunt-all.sh --json`.

The script does not need the executable bit; `bash hunt-all.sh` works as it is.
If you prefer, `chmod +x hunt-all.sh` and run `./hunt-all.sh`.

**The first run is slow.** It reads the page of every listing it finds. Later
runs report only new listings, price cuts and status changes. Do not add
`--no-details` to a real run: the keyword filters need the listing description,
and the search card does not carry one.

## The three sets

| Stream | Criteria files | What it finds | Research |
| --- | --- | --- | --- |
| HMO | `criteria/hmo-merton-existing.yaml`, `criteria/hmo-merton-conversion.yaml`, `criteria/hmo-south-london-existing.yaml`, `criteria/hmo-south-london-conversion.yaml`, `criteria/hmo-southend-existing.yaml`, `criteria/hmo-southend-hospital.yaml` | Rooms to let: existing licensed HMOs, and 4+ bed houses to convert, in Merton, near south London stations and around Southend hospital | [hmo-search.md](hmo-search.md) |
| Flip | `search_criteria_flip_london.yaml`, `search_criteria_flip_southend.yaml` | Tired houses to refurbish and resell: modernisation, probate, cash buyers, auction lots | [flip-search.md](flip-search.md) |
| Upsize | `criteria/upsize/upsize-cheam.yaml`, `criteria/upsize/upsize-new-malden.yaml`, `criteria/upsize/upsize-carshalton.yaml`, `criteria/upsize/upsize-epsom.yaml`, `criteria/upsize/upsize-thames-ditton.yaml` | 4-5 bed detached and semi-detached houses with a garden, up to £1.55m, for the move out of a 3-bed in Morden | [upsize-1.5m.md](upsize-1.5m.md) |

## Run one file at a time

```bash
# HMO, Merton: existing HMOs for sale
python -m rightmove hunt --criteria criteria/hmo-merton-existing.yaml --out reports/hmo

# HMO, Merton: houses to convert
python -m rightmove hunt --criteria criteria/hmo-merton-conversion.yaml --out reports/hmo

# HMO, south London stations
python -m rightmove hunt --criteria criteria/hmo-south-london-existing.yaml --out reports/hmo
python -m rightmove hunt --criteria criteria/hmo-south-london-conversion.yaml --out reports/hmo

# HMO, Southend-on-Sea
python -m rightmove hunt --criteria criteria/hmo-southend-existing.yaml --out reports/hmo
python -m rightmove hunt --criteria criteria/hmo-southend-hospital.yaml --out reports/hmo

# Flip
python -m rightmove hunt --criteria search_criteria_flip_london.yaml --out reports/flip-london
python -m rightmove hunt --criteria search_criteria_flip_southend.yaml --out reports/flip-southend

# Upsize, one area at a time
python -m rightmove hunt --criteria criteria/upsize/upsize-cheam.yaml --out reports/upsize
python -m rightmove hunt --criteria criteria/upsize/upsize-new-malden.yaml --out reports/upsize
python -m rightmove hunt --criteria criteria/upsize/upsize-carshalton.yaml --out reports/upsize
python -m rightmove hunt --criteria criteria/upsize/upsize-epsom.yaml --out reports/upsize
python -m rightmove hunt --criteria criteria/upsize/upsize-thames-ditton.yaml --out reports/upsize
```

`search_criteria.yaml` at the top of the repo is the example file. The daily
schedule still runs only that one, so nothing here changes the 07:00 job.

## Things to know

* **One database.** All of the above write to `data/rightmove.sqlite3`. A
  listing found by two searches is read once, and its price history is kept.
* **One report folder per stream.** A run writes `latest.md` and `latest.json`,
  so a second run in the same folder replaces the first. Use a different `--out`
  for each stream, as above.
* **A URL is honoured.** Where a criteria file pins a Rightmove results URL, the
  hunt rebuilds the search from it, including `sortType`. That matters for the
  HMO files: `keywords=hmo` only ranks the results with `sortType=18`.
* **The keyword filter is local.** Rightmove's keyword box ranks matches, it
  does not filter them. Each file's `must_have_keywords` does the real filtering
  after the listing page has been read.
* **Licensing comes first.** An HMO needs planning consent and a licence before
  you let it. The rules differ per borough and are in
  [hmo-search.md](hmo-search.md); read that before you offer on a house.
