"""
phase3_osm_fetch.py — select validation windows (deterministic, result-blind)
and download OSM building data for them.

Selection protocol (fixed BEFORE any OSM data is seen; no result-based filtering):
  1. Eligible = partition tiles with >= 1,000 MS buildings (in our local sample).
  2. Validation window per tile = the 0.05 deg grid cell containing the MEDIAN
     (lon, lat) of that tile's sampled MS building centroids -> guarantees MS
     buildings exist in the window, is deterministic, and does not look at OSM
     at all (cannot bias toward agreement).
  3. Stratify eligible tiles by (density tertile x valid-confidence tertile),
     sample up to N per stratum with seed 42, max 1 tile per region for
     geographic spread.

Source: Overpass API (full-planet instance) https://maps.mail.ru/osm/tools/overpass/api/interpreter
  - overpass-api.de is unreachable from this network (connect timeout);
    overpass.osm.ch is Switzerland-only (verified: returned 0 buildings for a
    Togo bbox); kumi/private.coffee timed out. maps.mail.ru answered with
    timestamp_osm_base 2026-10-01. All raw responses + osm3s timestamps are
    saved for provenance.
  - Geofabrik .osm.pbf downloads are broken from this network (server/proxy
    redirect loop on binary files; HTML index pages work). Documented as a
    network limitation, recorded in the report.

Query per window:  (way[building](bbox); relation[building](bbox);); out geom;
Politeness: sequential only, 3 s delay, backoff x10*attempt on 429/504/400.
"""
import argparse
import datetime
import json
import math
import os
import time

import pandas as pd
import requests

OUT = "analysis"
OSM_DIR = os.path.join(OUT, "osm_raw")
ENDPOINT = os.environ.get(
    "TRUSTPRINT_OVERPASS_URL", "https://maps.mail.ru/osm/tools/overpass/api/interpreter"
)
UA = {"User-Agent": os.environ.get("TRUSTPRINT_USER_AGENT", "TrustPrint-research/1.0")}
DELAY = 3.0
MAX_RETRIES = 3
WINDOW_DEG = 0.05
SEED = 42

# region -> coarse geographic macro-region (for reporting/diversity checks only;
# derived by hand from Microsoft's Location names; no coordinate-based country guessing)
MACRO = {}


def macro_of(region: str) -> str:
    r = region
    africa = {"Abyei", "Algeria", "Angola", "Benin", "Botswana", "BurkinaFaso", "Burundi", "Cameroon",
              "CapeVerde", "CentralAfricanRepublic", "Chad", "Comoros", "Congo", "CongoDRC",
              "CoteDIvoire", "IvoryCoast", "Djibouti", "Egypt", "EquatorialGuinea", "Eritrea", "Eswatini",
              "Ethiopia", "Gabon", "Gambia", "Ghana", "Guinea", "GuineaBissau", "Kenya", "Lesotho",
              "Liberia", "Libya", "Madagascar", "Malawi", "Mali", "Mauritania", "Mauritius",
              "Morocco", "Mozambique", "Namibia", "Niger", "Nigeria", "Rwanda", "SaoTomeandPrincipe",
              "Senegal", "Seychelles", "SierraLeone", "Somalia", "SouthAfrica", "SouthSudan",
              "Sudan", "Tanzania", "Togo", "Tunisia", "Uganda", "Zambia", "Zimbabwe", "Africa",
              "WesternSahara", "Somaliland", "Mayotte", "Reunion", "StHelena"}
    europe = {"Albania", "Andorra", "Austria", "Belarus", "Belgium", "BosniaandHerzegovina",
              "Bulgaria", "Croatia", "Cyprus", "Czechia", "CzechRepublic", "Denmark", "Estonia",
              "Finland", "France", "Germany", "Gibraltar", "Greece", "Hungary", "Iceland", "Ireland",
              "Italy", "Kosovo", "Latvia", "Liechtenstein", "Lithuania", "Luxembourg", "Malta",
              "Moldova", "Monaco", "Montenegro", "Netherlands", "NorthMacedonia", "Norway", "Poland",
              "Portugal", "Romania", "Russia", "SanMarino", "Serbia", "Slovakia", "Slovenia",
              "Spain", "Sweden", "Switzerland", "Ukraine", "UnitedKingdom", "VaticanCity",
              "IsleofMan", "Jersey", "Guernsey", "FaroeIslands", "Svalbard", "GolanHeights",
              "GolanHeightsSubdistrict", "Europe", "FrenchGuiana", "Martinique", "Guadeloupe",
              "French-Martinique", "French-Guadeloupe", "Azores", "Madeira", "CanaryIslands",
              "Sicily", "Bermuda", "Fransland", "SvalbardandJanMayen"}
    americas = {"AntiguaandBarbuda", "Argentina", "Bahamas", "Barbados", "Belize", "Bolivia",
                "Brazil", "Canada", "Chile", "Colombia", "CostaRica", "Cuba", "Dominica",
                "DominicanRepublic", "Ecuador", "ElSalvador", "Grenada", "Guatemala", "Guyana",
                "Haiti", "Honduras", "Jamaica", "Mexico", "Nicaragua", "Panama", "Paraguay", "Peru",
                "PuertoRico", "SaintLucia", "StKittsandNevis", "StMartin", "leSaint-Martin",
                "StVincentandtheGrenadines", "Suriname", "TrinidadandTobago", "UnitedStates",
                "Uruguay", "Venezuela", "UnitedStatesVirginIslands", "USVirginIslands",
                "AmericanSamoa", "Guam", "NorthernMarianaIslands", "Aruba", "Bonaire", "Curacao",
                "CaymanIslands", "BritishVirginIslands", "Anguilla", "Montserrat",
                "TurksandCaicosIslands", "Greenland", "SaintBarthelemy", "Bermuda",
                "DominicanRep", "StPierreandMiquelon", "Caribbean", "NorthAmerica",
                "SouthAmerica", "CentralAmerica", "US", "USA"}
    asia_pacific = {"Afghanistan", "Armenia", "Azerbaijan", "Bahrain", "Bangladesh", "Bhutan",
                    "Brunei", "Cambodia", "China", "Georgia", "India", "Indonesia", "Iran", "Iraq",
                    "Israel", "Japan", "Jordan", "Kazakhstan", "Kuwait", "Kyrgyzstan", "Laos",
                    "Lebanon", "Malaysia", "Maldives", "Mongolia", "Myanmar", "Nepal", "NorthKorea",
                    "Oman", "Pakistan", "Palestine", "Philippines", "Qatar", "SaudiArabia",
                    "Singapore", "SouthKorea", "SriLanka", "Syria", "Taiwan", "Tajikistan",
                    "Thailand", "TimorLeste", "Turkey", "Turkmenistan", "UnitedArabEmirates",
                    "Uzbekistan", "Vietnam", "Yemen", "WestBank", "Gaza", "StateofQatar",
                    "HongKong", "Macao", "Asia", "MiddleEast", "BritishIndianOceanTerritory",
                    "ChristmasIsland", "CocosKeelingIslands", "NorfolkIsland", "Palau",
                    "FederatedStatesofMicronesia", "MarshallIslands", "Kiribati", "Nauru",
                    "Tuvalu", "Vanuatu", "Fiji", "NewCaledonia", "FrenchPolynesia", "Samoa",
                    "Tonga", "SolomonIslands", "PapuaNewGuinea", "Australia", "NewZealand",
                    "Oceania"}
    if r in africa:
        return "Africa"
    if r in europe:
        return "Europe"
    if r in americas:
        return "Americas"
    if r in asia_pacific:
        return "Asia-Pacific"
    return "Other/Undeclared"


def quadkey_bbox(quadkey: str):
    level = len(quadkey)
    tile_x = tile_y = 0
    for i in range(level, 0, -1):
        mask = 1 << (i - 1)
        digit = quadkey[level - i]
        if digit == "1":
            tile_x |= mask
        elif digit == "2":
            tile_y |= mask
        elif digit == "3":
            tile_x |= mask
            tile_y |= mask
    n = 2 ** level
    lon_min = tile_x / n * 360.0 - 180.0
    lon_max = (tile_x + 1) / n * 360.0 - 180.0
    lat_max = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * tile_y / n))))
    lat_min = math.degrees(math.atan(math.sinh(math.pi * (1 - 2 * (tile_y + 1) / n))))
    return lon_min, lat_min, lon_max, lat_max


def select_windows(n_per_stratum=2, n_tiles_target=24):
    fs = pd.read_csv(os.path.join(OUT, "file_stats_enriched.csv"), dtype={"manifest_qk": str})
    sample = pd.read_parquet(os.path.join(OUT, "buildings_sample.parquet"),
                             columns=["region", "file_id", "qk_derived", "lon", "lat"])

    fs = fs[fs["n_records"] >= 1000].copy()
    # density tertiles with deterministic tie-breaking; confidence is bimodal in this
    # dataset (tiles are ~0% or ~100% covered), so stratify it as 3 classes:
    #   no_conf        : <1% of buildings carry a confidence value
    #   conf_low/high  : valid-confidence mean below/above the global median of such tiles
    dens_rank = fs["density_per_km2"].rank(method="first")
    fs["dens_t"] = pd.qcut(dens_rank, 3, labels=["low", "mid", "high"])
    conf_tiles = fs[fs["conf_valid_pct"] >= 1]
    conf_med = conf_tiles["conf_mean_valid"].median() if len(conf_tiles) else 1.0

    def conf_class(r):
        if r["conf_valid_pct"] < 1:
            return "no_conf"
        return "conf_low" if r["conf_mean_valid"] < conf_med else "conf_high"

    fs["conf_t"] = fs.apply(conf_class, axis=1)
    fs["stratum"] = fs["dens_t"].astype(str) + "|" + fs["conf_t"].astype(str)

    fs = fs.sample(frac=1, random_state=SEED)  # deterministic shuffle

    def build_window_row(row):
        """Return a window row for this tile or None if it fails the pre-registered
        eligibility rules (>=20 sampled MS buildings inside the median cell)."""
        region, qk, fid = row["region"], str(row["manifest_qk"]), int(row["file_id"])
        sub = sample[(sample["region"] == region) & (sample["file_id"] == fid)]
        if len(sub) == 0:
            return None
        med_lon = float(sub["lon"].median())
        med_lat = float(sub["lat"].median())
        w_lon0 = math.floor(med_lon / WINDOW_DEG) * WINDOW_DEG
        w_lat0 = math.floor(med_lat / WINDOW_DEG) * WINDOW_DEG
        in_win = sub[(sub["lon"] >= w_lon0) & (sub["lon"] < w_lon0 + WINDOW_DEG) &
                     (sub["lat"] >= w_lat0) & (sub["lat"] < w_lat0 + WINDOW_DEG)]
        if len(in_win) < 20:  # need enough MS buildings in window to compare
            return None
        return dict(
            region=region, quadkey=qk, file_id=fid,
            window_id=f"{region}_{qk}",
            lon0=round(w_lon0, 6), lat0=round(w_lat0, 6),
            lon1=round(w_lon0 + WINDOW_DEG, 6), lat1=round(w_lat0 + WINDOW_DEG, 6),
            macro=macro_of(region),
            tile_density_per_km2=round(float(row["density_per_km2"]), 2),
            tile_conf_valid_pct=round(float(row["conf_valid_pct"]), 2),
            tile_n_records=int(row["n_records"]),
            ms_sample_in_window=len(in_win),
        )

    chosen = []
    used_regions = set()
    counts = {}
    accepted = []
    for _, row in fs.iterrows():
        s = row["stratum"]
        if counts.get(s, 0) >= n_per_stratum:
            continue
        if row["region"] in used_regions:
            continue
        chosen.append(row)
        used_regions.add(row["region"])
        counts[s] = counts.get(s, 0) + 1
        w = build_window_row(row)
        if w is not None:
            accepted.append(w)
        if len(chosen) >= n_tiles_target:
            break

    # macro-region top-up (still result-blind): guarantee geographic spread by adding
    # up to 2 ACCEPTED windows for any macro-group with none, chosen by highest tile
    # density, one tile per region, never looking at OSM.
    accepted_regions = {w["region"] for w in accepted}
    accepted_macros = {w["macro"] for w in accepted}
    all_macros = {macro_of(r) for r in fs["region"]}
    deficit = sorted(all_macros - accepted_macros)
    for mac in deficit:
        added = 0
        cand = fs[fs["region"].map(macro_of) == mac].sort_values(
            "density_per_km2", ascending=False)
        for _, row in cand.iterrows():
            if row["region"] in accepted_regions or row["region"] in used_regions:
                continue
            w = build_window_row(row)
            used_regions.add(row["region"])
            if w is None:
                continue
            accepted.append(w)
            accepted_regions.add(row["region"])
            added += 1
            if added >= 2:
                break

    rows = accepted
    sel = pd.DataFrame(rows)
    sel.to_csv(os.path.join(OUT, "osm_window_selection.csv"), index=False)
    print(f"selected {len(sel)} windows across {sel['region'].nunique()} regions")
    print(sel.groupby("macro").size().to_string())
    return sel


def overpass(query, timeout=120):
    last = None
    for attempt in range(1, MAX_RETRIES + 1):
        try:
            r = requests.post(ENDPOINT, data={"data": query}, headers=UA, timeout=timeout + 30)
            if r.status_code == 200:
                return r
            last = f"HTTP {r.status_code}"
            if r.status_code in (429, 504, 400, 503):
                wait = 10 * attempt
                print(f"    busy {last}, wait {wait}s (attempt {attempt})")
                time.sleep(wait)
                continue
        except requests.RequestException as e:
            last = str(e)[:120]
            print(f"    err {last} (attempt {attempt})")
            time.sleep(5 * attempt)
    raise RuntimeError(last)


def fetch_window(row):
    lon0, lat0, lon1, lat1 = row["lon0"], row["lat0"], row["lon1"], row["lat1"]
    bbox = f"({lat0},{lon0},{lat1},{lon1})"
    query = (f"[out:json][timeout:120];\n"
             f"(way[building]{bbox};\nrelation[building]{bbox};);\nout geom;")
    t = time.time()
    try:
        r = overpass(query)
    except RuntimeError as e:
        return {"status": f"failed: {e}", "window_id": row["window_id"]}
    try:
        data = r.json()
        if not isinstance(data, dict) or not isinstance(data.get("elements"), list) or data.get("remark"):
            raise ValueError("incomplete or invalid Overpass payload")
    except ValueError as e:
        return {"status": f"failed: {e}", "window_id": row["window_id"]}
    os.makedirs(OSM_DIR, exist_ok=True)
    path = os.path.join(OSM_DIR, f"{row['window_id']}.json")
    with open(path + ".part", "w", encoding="utf-8") as f:
        json.dump(data, f)
    os.replace(path + ".part", path)
    els = data.get("elements", [])
    n_ways = sum(1 for e in els if e["type"] == "way")
    n_rel = sum(1 for e in els if e["type"] == "relation")
    return {
        "status": "ok",
        "window_id": row["window_id"],
        "region": row["region"], "quadkey": row["quadkey"],
        "bbox": f"{lon0},{lat0},{lon1},{lat1}",
        "endpoint": ENDPOINT,
        "query": query,
        "retrieved_at_utc": datetime.datetime.now(datetime.timezone.utc).isoformat(),
        "osm_timestamp_base": data.get("osm3s", {}).get("timestamp_osm_base"),
        "osm_ways": n_ways, "osm_relations": n_rel,
        "n_elements": len(els),
        "bytes": os.path.getsize(path),
        "elapsed_sec": round(time.time() - t, 1),
        "sha_note": "raw response stored in analysis/osm_raw/",
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--skip-select", action="store_true")
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args()

    sel_path = os.path.join(OUT, "osm_window_selection.csv")
    if args.skip_select:
        if not os.path.exists(sel_path):
            ap.error(f"--skip-select requires {sel_path}")
        sel = pd.read_csv(sel_path, dtype={"quadkey": str})
    else:
        sel = select_windows()
    if args.limit:
        sel = sel.head(args.limit)

    done_path = os.path.join(OUT, "osm_fetch_log.csv")
    done = set()
    if os.path.exists(done_path):
        prev = pd.read_csv(done_path)
        done = set(prev[prev["status"] == "ok"]["window_id"])

    rows = []
    for _, row in sel.iterrows():
        raw_path = os.path.join(OSM_DIR, f"{row['window_id']}.json")
        if row["window_id"] in done and os.path.isfile(raw_path):
            print(f"  skip {row['window_id']} (already fetched)")
            continue
        print(f"  fetching {row['window_id']} ...", flush=True)
        res = fetch_window(row)
        rows.append(res)
        # incremental save
        dfnew = pd.DataFrame(rows)
        if os.path.exists(done_path):
            allrows = pd.concat([pd.read_csv(done_path), dfnew], ignore_index=True)
        else:
            allrows = dfnew
        allrows.drop_duplicates(subset=["window_id"], keep="last").to_csv(done_path, index=False)
        time.sleep(DELAY)

    print("fetch complete:", done_path)


if __name__ == "__main__":
    main()
