"""Look up latitude/longitude for every PG address with OpenStreetMap Nominatim.

Reads  : dataset/pghostelexcelnew.xlsx  (sheet "PG Data", made by clean_pg_excel.py)
Writes : dataset/geocodes.csv           (cache: one row per pg_id)
Then re-runs clean_pg_excel.py, which merges geocodes.csv into the Excel file.

Run:  python dataset/geocode_pg_addresses.py

Pro details
-----------
* Respects the Nominatim usage policy: 1 request/second, identifying User-Agent,
  results cached so a re-run only looks up rows that are not in the cache yet.
* Every search is restricted to the PG's own city (viewbox + bounded=1), so a
  result can never land in the wrong town.
* Tries progressively less specific queries and records how precise the hit was
  (geocode_precision): address > locality > landmark > area > city.
"""
from __future__ import annotations

import csv
import json
import re
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

import pandas as pd

HERE = Path(__file__).resolve().parent
EXCEL = HERE / "pghostelexcelnew.xlsx"
CACHE = HERE / "geocodes.csv"

ENDPOINT = "https://nominatim.openstreetmap.org/search"
USER_AGENT = "AlgoRooms-dataset-geocoder/1.0 (student PG booking project)"
DELAY_S = 1.1

# lon_min, lat_max, lon_max, lat_min  (Nominatim viewbox order: x1,y1,x2,y2)
CITY_BOX = {
    "Noida": (77.28, 28.66, 77.53, 28.44),
    "Ghaziabad": (77.30, 28.82, 77.62, 28.58),
    "Meerut": (77.55, 29.12, 77.82, 28.88),
    "Gurugram": (76.90, 28.56, 77.16, 28.33),
}
CITY_CENTRE = {
    "Noida": (28.5355, 77.3910),
    "Ghaziabad": (28.6692, 77.4538),
    "Meerut": (28.9845, 77.7064),
    "Gurugram": (28.4595, 77.0266),
}
FIELDS = ["pg_id", "latitude", "longitude", "geocode_precision", "geocode_query", "geocode_match"]


def strip_numbers(location: str) -> str:
    """Drop plot/house numbers that OSM does not know, keep 'Sector 62' / 'NH24'."""
    text = re.sub(r"\b(plot|house|h\.?\s*no|flat|shop|khasra)\b\.?\s*(no\.?|number)?\s*[\w/-]*", " ", location, flags=re.I)
    tokens = []
    for tok in re.split(r"[\s,]+", text):
        if not tok:
            continue
        keep = not re.search(r"\d", tok) or re.fullmatch(r"(NH|SH)?-?\d{1,3}[A-Z]?", tok, re.I)
        if keep:
            tokens.append(tok)
    out = " ".join(tokens)
    # 'Sector 62' needs its number; re-attach numbers that follow 'Sector'/'Phase'/'Block'
    for m in re.finditer(r"\b(sector|phase|block)\s*-?\s*(\d+[A-Z]?)", location, re.I):
        if m.group(0).lower() not in out.lower():
            out += f" {m.group(1).title()} {m.group(2)}"
    return re.sub(r"\s+", " ", out).strip(" ,")


GENERIC = {
    "near", "behind", "opposite", "opp", "road", "rd", "marg", "street", "lane", "gali", "colony", "nagar",
    "vihar", "enclave", "block", "sector", "phase", "market", "area", "industrial", "extension", "ext",
    "puram", "puri", "society", "complex", "village", "pg", "hostel", "the", "and", "of", "main", "new",
    "old", "chowk", "city", "noida", "ghaziabad", "meerut", "gurugram", "uttar", "pradesh", "haryana",
    "india", "engineering", "college", "university", "school", "hospital", "no", "number", "tower",
    "floor", "near", "house", "room", "rk", "bhk",
}


def distinctive_words(text: str) -> set[str]:
    words = {w.lower() for w in re.findall(r"[A-Za-z]+|\d+[A-Za-z]?", text)}
    keep = {w for w in words if w not in GENERIC and not w.isdigit() and len(w) > 1}
    return keep or {w for w in words if any(ch.isdigit() for ch in w)}


def sectors(text: str) -> set[str]:
    return {s.lower() for s in re.findall(r"sector[\s-]*(\d+[A-Za-z]?)", text, re.I)}


def plausible(query: str, hit: dict) -> bool:
    """Reject fuzzy OSM matches.

    * If the query names a sector, the result must be in that same sector
      ('Sector 63' must not match 'house 63, Sector 64').
    * The result must share a distinctive word with the first part of the query.
    """
    name = hit.get("display_name", "")
    wanted_sectors = sectors(query)
    if wanted_sectors and not (wanted_sectors & sectors(name)):
        return False
    head = query.split(",")[0]
    needed = distinctive_words(head)
    if not needed:
        return True
    found = {w.lower() for w in re.findall(r"[A-Za-z]+|\d+[A-Za-z]?", name)}
    return bool(needed & found)


def revalidate_cache(cache: dict) -> int:
    """Drop cached hits that fail the current plausibility rules so they are looked up again."""
    bad = [pid for pid, r in cache.items()
           if r.get("geocode_precision") not in ("city", "")
           and not plausible(r.get("geocode_query", ""), {"display_name": r.get("geocode_match", "")})]
    for pid in bad:
        del cache[pid]
    return len(bad)


def candidates(row) -> list[tuple[str, str]]:
    loc, area, city, state = (str(row[k]) if pd.notna(row[k]) else "" for k in ("location", "area", "city", "state"))
    city_tail = ", ".join(p for p in (city, state, "India") if p)
    simple = strip_numbers(loc)
    with_area = lambda q: f"{q}, {area}, {city_tail}" if area and area.lower() not in q.lower() else f"{q}, {city_tail}"
    near = re.search(r"\b(?:near|behind|opposite|opp\.?)\s+(.+)", simple, re.I)
    head = simple[:near.start()].strip(" ,") if near else simple
    head_words = head.split()
    out = [("address", row["full_address"])]
    if simple:
        out.append(("locality", with_area(simple)))
    if head and head != simple:
        out.append(("locality", with_area(head)))
    if len(head_words) > 3:
        out.append(("locality", with_area(" ".join(head_words[:3]))))
    if len(head_words) > 2:
        out.append(("locality", with_area(" ".join(head_words[:2]))))
    if near:
        out.append(("landmark", f"{near.group(1)}, {city_tail}"))
    if area:
        out.append(("area", f"{area}, {city_tail}"))
    seen, unique = set(), []
    for precision, query in out:
        key = query.lower()
        if key not in seen and query.strip(", "):
            seen.add(key)
            unique.append((precision, query))
    return unique


def search(query: str, city: str):
    params = {"q": query, "format": "jsonv2", "limit": 5, "countrycodes": "in"}
    if city in CITY_BOX:
        params["viewbox"] = ",".join(map(str, CITY_BOX[city]))
        params["bounded"] = 1
    req = urllib.request.Request(f"{ENDPOINT}?{urllib.parse.urlencode(params)}",
                                 headers={"User-Agent": USER_AGENT, "Accept-Language": "en"})
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                data = json.load(resp)
            return data or []
        except Exception as exc:  # network hiccup / 429: back off and retry
            wait = 5 * (attempt + 1)
            print(f"    retry in {wait}s ({exc})", flush=True)
            time.sleep(wait)
    return []


def load_cache() -> dict:
    if not CACHE.exists():
        return {}
    with CACHE.open(newline="", encoding="utf-8") as fh:
        return {r["pg_id"]: r for r in csv.DictReader(fh)}


def save_cache(cache: dict):
    with CACHE.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=FIELDS)
        writer.writeheader()
        for pg_id in sorted(cache):
            writer.writerow({k: cache[pg_id].get(k, "") for k in FIELDS})


def main():
    # Windows consoles default to cp1252; never crash on a name with non-Latin characters
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    df = pd.read_excel(EXCEL, sheet_name="PG Data")
    cache = load_cache()
    dropped = revalidate_cache(cache)
    if dropped:
        print(f"Re-checking {dropped} cached results that fail the current match rules", flush=True)
        save_cache(cache)
    todo =df[~df["pg_id"].isin(cache)]
    print(f"{len(df)} PGs, {len(cache)} cached, {len(todo)} to look up", flush=True)

    for n, (_, row) in enumerate(todo.iterrows(), start=1):
        result = {"pg_id": row["pg_id"]}
        for precision, query in candidates(row):
            hits = search(query, row["city"])
            time.sleep(DELAY_S)
            hit = next((h for h in hits if plausible(query, h)), None)
            if hit:
                result.update(latitude=round(float(hit["lat"]), 6), longitude=round(float(hit["lon"]), 6),
                              geocode_precision=precision, geocode_query=query,
                              geocode_match=hit.get("display_name", "")[:200])
                break
        else:
            lat, lng = CITY_CENTRE.get(row["city"], ("", ""))
            result.update(latitude=lat, longitude=lng, geocode_precision="city",
                          geocode_query="(city centre fallback)", geocode_match="")
        cache[row["pg_id"]] = result
        save_cache(cache)  # save every row so an interrupted run loses nothing
        print(f"[{n}/{len(todo)}] {row['pg_id']:9} {result['geocode_precision']:9} {row['pg_name'][:40]}", flush=True)

    counts = pd.Series([r["geocode_precision"] for r in cache.values()]).value_counts()
    print("\nPrecision summary:\n" + counts.to_string())

    sys.path.insert(0, str(HERE))
    import clean_pg_excel  # noqa: E402  (re-build the Excel with coordinates merged in)
    clean_pg_excel.main()


if __name__ == "__main__":
    main()
