"""Clean the raw PG/hostel listings sheet into a consistent, app- and ML-ready dataset.

Input : dataset/raw/pghostelexcelnew_original.xlsx  (untouched original)
Output: dataset/pghostelexcelnew.xlsx               (cleaned, 3 sheets)

Run from anywhere:  python dataset/clean_pg_excel.py

Rules
-----
* A value counts as "missing" when it is blank or a placeholder such as
  "Not Available", "Not listed", "Not Verified", "Unknown".
* A column is removed when more than DROP_THRESHOLD of its rows are missing.
* Remaining columns are standardised (Yes/No, numbers, fixed categories) and
  placeholders become empty cells, so code can treat them as null.
"""
from __future__ import annotations

import re
from pathlib import Path

import pandas as pd
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter

HERE = Path(__file__).resolve().parent
RAW = HERE / "raw" / "pghostelexcelnew_original.xlsx"
OUT = HERE / "pghostelexcelnew.xlsx"
GEOCODES = HERE / "geocodes.csv"  # written by geocode_pg_addresses.py

DROP_THRESHOLD = 0.50
MISSING_TOKENS = {
    "", "nan", "none", "null", "-", "n/a", "na", "unknown", "not available",
    "not listed", "not verified", "not independently verified",
}


# ---------- helpers ----------
def clean_text(value) -> str:
    """Trim, collapse whitespace; return '' for placeholders."""
    if value is None or (isinstance(value, float) and pd.isna(value)):
        return ""
    text = re.sub(r"\s+", " ", str(value)).strip()
    return "" if text.lower() in MISSING_TOKENS else text


def is_missing(value) -> bool:
    return clean_text(value) == ""


def yes_no(value, yes_words=("yes", "available", "included"), no_words=("no", "not available")):
    text = clean_text(value).lower()
    if not text:
        return ""
    if any(w in text for w in no_words if w != "no") or text == "no":
        return "No"
    if any(w in text for w in yes_words):
        return "Yes"
    return ""


# ---------- column normalisers ----------
def norm_gender(v):
    t = clean_text(v).lower()
    if not t or "confirm gender" in t:
        return ""
    if any(k in t for k in ("co-", "co ", "any", "boys/girls", "coliving", "co-living")):
        return "Co-ed"
    if "girl" in t or "female" in t:
        return "Girls"
    if "boy" in t or "male" in t:
        return "Boys"
    return ""


def norm_price(v):
    """Return (price_min, price_max). Open-ended prices ('onwards', 'from') get no max."""
    t = clean_text(v)
    if not t:
        return None, None
    nums = [int(n.replace(",", "")) for n in re.findall(r"\d[\d,]*", t)]
    nums = [n for n in nums if 500 <= n <= 100000]
    if not nums:
        return None, None
    low, high = min(nums), max(nums)
    if len(nums) == 1 and re.search(r"onward|from", t, re.I):
        return low, None
    return low, high


def norm_ac(v):
    t = clean_text(v).lower()
    if not t:
        return ""
    if "both" in t:
        return "Both"
    if "not" in t:
        return "No"
    if "available" in t or t == "yes":
        return "Yes"
    return ""


def norm_sharing(v):
    t = clean_text(v).lower()
    if not t:
        return ""
    found = []
    rules = [
        ("Single", r"single|private|\b1\b"),
        ("Double", r"double|twin|\b2\b"),
        ("Triple", r"triple|\b3\b"),
        ("Four", r"four|quad|\b4\b"),
    ]
    for label, pattern in rules:
        if re.search(pattern, t):
            found.append(label)
    if not any(x in found for x in ("Double", "Triple", "Four")) and re.search(r"shar|multi", t):
        found.append("Shared")
    return ", ".join(found)


def norm_food(v):
    t = clean_text(v).lower()
    if not t:
        return ""
    if t == "no":
        return "No"
    if "optional" in t or "extra" in t or "tiffin" in t:
        return "Optional"
    if t == "yes" or any(k in t for k in ("meal", "include", "food", "breakfast")):
        return "Yes"
    return ""


def norm_electricity(v):
    t = clean_text(v).lower()
    if not t:
        return ""
    if "backup" in t or "inverter" in t:
        return "24 hrs + Power backup"
    if "24" in t:
        return "24 hrs"
    return ""


def norm_cleaning(v):
    t = clean_text(v).lower()
    if not t:
        return ""
    if t == "no":
        return "No"
    if t == "yes" or "clean" in t or "housekeeping" in t:
        return "Yes"
    return ""


def norm_rating(v):
    """Return (rating, count_from_text). '4.5(172)' -> (4.5, 172). Invalid/0 -> None."""
    t = clean_text(v)
    m = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(?:\((\d+)\))?", t)
    if not m:
        return None, None
    rating = float(m.group(1))
    count = int(m.group(2)) if m.group(2) else None
    if not 0 < rating <= 5:
        rating = None
    return rating, count


def norm_int(v):
    t = clean_text(v)
    return int(float(t)) if re.fullmatch(r"\d+(\.0+)?", t) else None


def norm_listing_type(v):
    t = clean_text(v).lower()
    if not t or "pending" in t:
        return ""
    if "hostel" in t:
        return "Hostel"
    if "homestay" in t:
        return "Homestay"
    if "guest house" in t:
        return "Guest House"
    if "apartment" in t or "residential" in t:
        return "Apartment"
    if "rental" in t or "room" in t:
        return "Rental Room"
    return "PG"


def norm_verification(v):
    t = clean_text(v).lower()
    if any(k in t for k in ("closed", "inactive", "historical")):
        return "Inactive"
    if "partial" in t:
        return "Partially Verified"
    if "pending" in t:
        return "Pending Verification"
    return "Unverified"


STATE = {"Noida": "Uttar Pradesh", "Ghaziabad": "Uttar Pradesh", "Meerut": "Uttar Pradesh", "Gurugram": "Haryana"}


def split_city(raw_city):
    """'Noida Sector 62' -> ('Noida', 'Sector 62')."""
    t = clean_text(raw_city)
    m = re.match(r"(Noida)\s+(.*)", t, re.I)
    return (m.group(1).title(), m.group(2)) if m else (t, "")


def build_address(location, area, city):
    parts = [location]
    if area and area.lower() not in location.lower():
        parts.append(area)
    if city.lower() not in location.lower():
        parts.append(city)
    parts += [STATE.get(city, ""), "India"]
    return ", ".join(p for p in parts if p)


# ---------- pipeline ----------
def main():
    raw = pd.read_excel(RAW, dtype=object)
    raw.columns = [c.strip() for c in raw.columns]
    raw = raw.rename(columns={"Wifi": "wifi"})
    n = len(raw)

    # 1. Column report and removal of mostly-missing columns
    report = []
    for col in raw.columns:
        missing = int(raw[col].map(is_missing).sum())
        share = missing / n
        dropped = share > DROP_THRESHOLD
        report.append({"column": col, "missing_rows": missing, "missing_%": round(share * 100, 1),
                       "decision": "REMOVED" if dropped else "kept"})
    dropped_cols = [r["column"] for r in report if r["decision"] == "REMOVED"]
    df = raw.drop(columns=dropped_cols)

    # 2. Normalise kept columns
    out = pd.DataFrame()
    ids = df["pg_id"].map(clean_text)
    dup_rank = ids.groupby(ids).cumcount()
    out["pg_id"] = [i if r == 0 else f"{i}-{r + 1}" for i, r in zip(ids, dup_rank)]
    out["pg_name"] = df["pg_name"].map(clean_text)
    out["location"] = df["location"].map(clean_text)
    city_area = df["city"].map(split_city)
    out["area"] = [a for _, a in city_area]
    out["city"] = [c for c, _ in city_area]
    out["state"] = out["city"].map(lambda c: STATE.get(c, ""))
    out["full_address"] = [build_address(l, a, c) for l, a, c in zip(out["location"], out["area"], out["city"])]
    out["gender"] = df["gender"].map(norm_gender)
    prices = df["monthly_price"].map(norm_price)
    out["price_min"] = pd.array([p[0] for p in prices], dtype="Int64")
    out["price_max"] = pd.array([p[1] for p in prices], dtype="Int64")
    out["ac"] = df["ac"].map(norm_ac)
    out["wifi"] = df["wifi"].map(yes_no)
    out["sharing_options"] = df["bed_sharing"].map(norm_sharing)
    out["water_availability"] = df["water_availability"].map(lambda v: "24 hrs" if "24" in clean_text(v) else "")
    out["food_mess"] = df["food_mess"].map(norm_food)
    out["electricity_availability"] = df["electricity_availability"].map(norm_electricity)
    out["fully_furnished"] = df["fully_furnished"].map(
        lambda v: yes_no(v, yes_words=("yes", "furnished")))
    out["laundry"] = df["laundry"].map(yes_no)
    out["room_cleaning"] = df["room_cleaning"].map(norm_cleaning)
    out["parking_availability"] = df["parking_availability"].map(
        lambda v: "Bike parking" if "parking" in clean_text(v).lower() else "")
    ratings = df["average_rating"].map(norm_rating)
    counts = df["review_count"].map(norm_int)
    out["average_rating"] = [r for r, _ in ratings]
    out["review_count"] = pd.array(
        [c if c is not None else rc for c, (_, rc) in zip(counts, ratings)], dtype="Int64")
    out["review_comments"] = df["review_comments"].map(clean_text)
    out["review_source"] = df["review_source"].map(clean_text)
    out["listing_type"] = df["data_type"].map(norm_listing_type)
    out["verification_status"] = df["verification_status"].map(norm_verification)
    out["is_active"] = out["verification_status"].ne("Inactive").map({True: "Yes", False: "No"})
    out["ai_recommendation_notes"] = df["ai_recommendation_notes"].map(clean_text)

    # Coordinates from geocode_pg_addresses.py (if it has been run)
    if GEOCODES.exists():
        geo = pd.read_csv(GEOCODES, dtype={"pg_id": str})
        geo = geo[["pg_id", "latitude", "longitude", "geocode_precision"]]
        out = out.merge(geo, on="pg_id", how="left")
        # keep the columns next to the address
        cols = list(out.columns)
        for c in ("geocode_precision", "longitude", "latitude"):
            cols.remove(c)
            cols.insert(cols.index("full_address") + 1, c)
        out = out[cols]

    key = ["price_min", "ac", "wifi", "sharing_options", "food_mess", "laundry", "average_rating"]
    known = out[key].apply(lambda s: s.notna() & s.astype(str).ne("") & s.astype(str).ne("<NA>"))
    out["data_completeness_%"] = (known.mean(axis=1) * 100).round().astype(int)

    # 3. Data-quality notes
    notes = []
    for raw_id, count in ids.value_counts().items():
        if count > 1:
            notes.append(("Duplicate pg_id", raw_id, f"{count} rows shared this id; later rows renamed {raw_id}-2, ..."))
    same = out[out.duplicated(["pg_name", "location"], keep=False)]
    for (name, loc), grp in same.groupby(["pg_name", "location"]):
        notes.append(("Same PG listed more than once", ", ".join(grp["pg_id"]),
                      f"'{name}' at '{loc}': kept all rows (prices differ, likely different room types)"))
    for _, r in out[out["is_active"] == "No"].iterrows():
        notes.append(("Inactive listing", r["pg_id"], f"'{r['pg_name']}' is closed/historical; hide it in the app"))
    sparse = out[out["data_completeness_%"] < 30]
    notes.append(("Low-detail rows", f"{len(sparse)} rows",
                  "Under 30% of key fields known (mostly name + address only). Kept for listing/map, "
                  "excluded from ML training."))
    for col in ("wifi", "water_availability", "parking_availability", "fully_furnished"):
        vals = sorted(v for v in out[col].unique() if v)
        notes.append(("Single-value column", col,
                      f"Only {vals} or blank. Fine for display, carries no signal for ML."))

    # Post-cleaning missing % for the kept columns
    for r in report:
        if r["decision"] == "kept":
            cols = {"monthly_price": "price_min", "bed_sharing": "sharing_options",
                    "data_type": "listing_type"}.get(r["column"], r["column"])
            if cols in out:
                s = out[cols]
                miss = (s.isna() | s.astype(str).isin(["", "<NA>"])).sum()
                r["missing_%_after_cleaning"] = round(miss / n * 100, 1)

    write(out, pd.DataFrame(report), pd.DataFrame(notes, columns=["issue", "rows", "detail"]))
    print(f"Rows: {n}  |  columns kept: {out.shape[1]}  |  removed: {dropped_cols}")


def write(data: pd.DataFrame, report: pd.DataFrame, notes: pd.DataFrame):
    rules = pd.DataFrame({"rule": [
        f"A column is removed when more than {int(DROP_THRESHOLD * 100)}% of rows are blank or placeholders "
        "(Not Available / Not listed / Not Verified / Unknown).",
        "Placeholders in kept columns are now empty cells.",
        "Yes/No columns use exactly 'Yes', 'No' or blank. AC can also be 'Both' (AC and non-AC rooms).",
        "monthly_price is split into price_min / price_max (numbers, INR). 'onwards' prices have no max.",
        "bed_sharing is standardised into sharing_options, e.g. 'Single, Double, Triple'.",
        "city is the town (Noida, Meerut, ...); the Noida sector moved to 'area'.",
        "full_address = location + area + city + state + India, for map geocoding.",
        "latitude/longitude come from OpenStreetMap (geocode_pg_addresses.py). geocode_precision says how exact "
        "they are: address > locality > landmark > area > city (city = city centre, approximate).",
        "gender is Boys / Girls / Co-ed or blank.",
        "verification_status is Partially Verified / Pending Verification / Unverified / Inactive.",
        "The untouched original is in dataset/raw/pghostelexcelnew_original.xlsx.",
    ]})
    header_fill = PatternFill("solid", fgColor="4A3B52")
    with pd.ExcelWriter(OUT, engine="openpyxl") as xw:
        for name, frame in (("PG Data", data), ("Column Report", report),
                            ("Data Quality Notes", notes), ("Cleaning Rules", rules)):
            frame.to_excel(xw, sheet_name=name, index=False)
            ws = xw.sheets[name]
            ws.freeze_panes = "A2"
            ws.auto_filter.ref = ws.dimensions
            for cell in ws[1]:
                cell.font = Font(bold=True, color="FFFFFF")
                cell.fill = header_fill
                cell.alignment = Alignment(vertical="center")
            for i, col in enumerate(frame.columns, start=1):
                longest = max([len(str(col))] + [len(str(v)) for v in frame[col].head(300)])
                ws.column_dimensions[get_column_letter(i)].width = min(max(10, longest + 2), 60)


if __name__ == "__main__":
    main()
