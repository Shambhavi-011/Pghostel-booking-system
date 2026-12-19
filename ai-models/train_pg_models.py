"""Train and evaluate the rent model on the cleaned PG dataset, and screen listings for odd prices.

Reads : dataset/pghostelexcelnew.xlsx (sheet "PG Data")
Writes: ai-models/models/v2/
          rent_model.joblib         full sklearn pipeline (preprocessing + model)
          metadata.json             features, versions, data hash, metrics
          model_report.md           human-readable evaluation
          listing_risk_report.csv   price-vs-expected screening for every priced listing

Run:  python ai-models/train_pg_models.py

Method
------
* Target: price_min (advertised starting rent, INR/month).
* Missing amenity values are kept as their own category ("Unknown"): whether a listing
  publishes a detail is itself informative, and dropping rows would waste a small dataset.
* Coordinates are used only when the geocode is more precise than "city centre".
* Every candidate is scored with repeated 5-fold cross-validation and compared with a
  baseline (median rent of the same city). A model is only worth shipping if it beats it.
* The fake-listing detector cannot be trained honestly: the new data has no fake/real labels.
  Instead, out-of-fold predictions flag listings priced far from what is expected. That is a
  screening signal for a moderator, not proof of fraud.
"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path

import joblib
import numpy as np
import pandas as pd
import sklearn
from sklearn.base import BaseEstimator, RegressorMixin, clone
from sklearn.compose import ColumnTransformer
from sklearn.ensemble import HistGradientBoostingRegressor, RandomForestRegressor
from sklearn.impute import SimpleImputer
from sklearn.linear_model import Ridge
from sklearn.metrics import mean_absolute_error, mean_absolute_percentage_error, r2_score
from sklearn.model_selection import RepeatedKFold, cross_val_predict, KFold
from sklearn.pipeline import Pipeline
from sklearn.preprocessing import OneHotEncoder, StandardScaler

ROOT = Path(__file__).resolve().parent.parent
DATA = ROOT / "dataset" / "pghostelexcelnew.xlsx"
OUT = Path(__file__).resolve().parent / "models" / "v2"
SEED = 42

CATEGORICAL = ["city", "area", "gender", "ac", "food_mess", "laundry", "room_cleaning",
               "electricity_availability", "listing_type"]
BINARY = ["has_single", "has_double", "has_triple", "has_four", "shared_unspecified", "sharing_unknown"]
NUMERIC = ["latitude", "longitude", "average_rating", "log_review_count"]
FEATURES = CATEGORICAL + BINARY + NUMERIC


# ---------- data ----------
def build_features(df: pd.DataFrame) -> pd.DataFrame:
    X = pd.DataFrame(index=df.index)
    for col in CATEGORICAL:
        X[col] = df[col].fillna("Unknown").astype(str).replace("", "Unknown")
    X["area"] = X["area"].replace("Unknown", "None")
    sharing = df["sharing_options"].fillna("")
    for label, col in (("Single", "has_single"), ("Double", "has_double"),
                       ("Triple", "has_triple"), ("Four", "has_four"), ("Shared", "shared_unspecified")):
        X[col] = sharing.str.contains(label).astype(int)
    X["sharing_unknown"] = sharing.eq("").astype(int)
    precise = df.get("geocode_precision", pd.Series("city", index=df.index)).fillna("city").ne("city")
    for col in ("latitude", "longitude"):
        X[col] = df[col].where(precise) if col in df else np.nan
    X["average_rating"] = df["average_rating"]
    X["log_review_count"] = np.log1p(df["review_count"])
    return X[FEATURES]


def preprocessor(scale: bool) -> ColumnTransformer:
    num_steps = [("impute", SimpleImputer(strategy="median", add_indicator=True))]
    if scale:
        num_steps.append(("scale", StandardScaler()))
    return ColumnTransformer([
        ("cat", OneHotEncoder(handle_unknown="ignore", min_frequency=3), CATEGORICAL),
        ("bin", "passthrough", BINARY),
        ("num", Pipeline(num_steps), NUMERIC),
    ])


class CityMedianBaseline(BaseEstimator, RegressorMixin):
    """Predict the median rent of the listing's city (overall median for unseen cities)."""

    def fit(self, X, y):
        frame = pd.DataFrame({"city": X["city"].values, "y": np.asarray(y)})
        self.medians_ = frame.groupby("city")["y"].median().to_dict()
        self.overall_ = float(np.median(y))
        return self

    def predict(self, X):
        return np.array([self.medians_.get(c, self.overall_) for c in X["city"]])


def candidates() -> dict:
    return {
        "baseline_city_median": CityMedianBaseline(),
        "ridge": Pipeline([("prep", preprocessor(scale=True)), ("model", Ridge(alpha=3.0))]),
        "random_forest": Pipeline([("prep", preprocessor(scale=False)),
                                   ("model", RandomForestRegressor(n_estimators=400, min_samples_leaf=3,
                                                                   random_state=SEED, n_jobs=-1))]),
        "gradient_boosting": Pipeline([("prep", preprocessor(scale=False)),
                                       ("model", HistGradientBoostingRegressor(
                                           max_depth=3, learning_rate=0.05, max_iter=300,
                                           min_samples_leaf=10, l2_regularization=1.0,
                                           random_state=SEED))]),
    }


def evaluate(model, X, y) -> dict:
    cv = RepeatedKFold(n_splits=5, n_repeats=3, random_state=SEED)
    maes, mapes, r2s = [], [], []
    for train, test in cv.split(X):
        m = clone(model).fit(X.iloc[train], y.iloc[train])
        pred = m.predict(X.iloc[test])
        maes.append(mean_absolute_error(y.iloc[test], pred))
        mapes.append(mean_absolute_percentage_error(y.iloc[test], pred))
        r2s.append(r2_score(y.iloc[test], pred))
    return {"mae": float(np.mean(maes)), "mae_std": float(np.std(maes)),
            "mape": float(np.mean(mapes)), "r2": float(np.mean(r2s))}


def main():
    OUT.mkdir(parents=True, exist_ok=True)
    df = pd.read_excel(DATA, sheet_name="PG Data")
    data = df[df["price_min"].notna()].reset_index(drop=True)
    X, y = build_features(data), data["price_min"].astype(float)
    print(f"Training rows: {len(data)} of {len(df)} (rows without a price are excluded)")

    results = {}
    for name, model in candidates().items():
        results[name] = evaluate(model, X, y)
        r = results[name]
        print(f"  {name:22} MAE Rs {r['mae']:7.0f} (+/- {r['mae_std']:.0f})  MAPE {r['mape']:.1%}  R2 {r['r2']:.2f}")

    best = min((n for n in results if n != "baseline_city_median"), key=lambda n: results[n]["mae"])
    base = results["baseline_city_median"]["mae"]
    gain = 1 - results[best]["mae"] / base
    print(f"Best: {best}  ({gain:.0%} lower error than the city-median baseline)")

    final = clone(candidates()[best]).fit(X, y)
    joblib.dump(final, OUT / "rent_model.joblib")

    # ---- listing screening from out-of-fold predictions (no listing is judged by a model that saw it)
    oof = cross_val_predict(clone(candidates()[best]), X, y, cv=KFold(5, shuffle=True, random_state=SEED))
    ratio = y / oof
    risk = pd.DataFrame({
        "pg_id": data["pg_id"], "pg_name": data["pg_name"], "city": data["city"],
        "listed_price": y.astype(int), "expected_price": oof.round(-1).astype(int),
        "price_ratio": ratio.round(2),
        "verification_status": data["verification_status"],
        "data_completeness_%": data["data_completeness_%"],
    })
    flags = []
    for _, r in risk.iterrows():
        reasons = []
        if r["price_ratio"] < 0.6:
            reasons.append("much cheaper than similar listings")
        elif r["price_ratio"] > 1.6:
            reasons.append("much pricier than similar listings")
        if r["data_completeness_%"] < 40:
            reasons.append("few details published")
        if r["verification_status"] in ("Unverified", "Pending Verification"):
            reasons.append("not verified")
        flags.append("; ".join(reasons))
    risk["review_reasons"] = flags
    risk["needs_review"] = risk["review_reasons"].str.contains("cheaper|pricier") | (
        risk["review_reasons"].str.count(";") >= 1)
    risk.sort_values(["needs_review", "price_ratio"], ascending=[False, True]).to_csv(
        OUT / "listing_risk_report.csv", index=False)

    # ---- metadata + report
    meta = {
        "model": "rent_model", "version": "2.0.0", "algorithm": best,
        "trained_at": datetime.now().isoformat(timespec="seconds"),
        "target": "price_min (INR / month)", "features": FEATURES,
        "categorical": CATEGORICAL, "binary": BINARY, "numeric": NUMERIC,
        "training_rows": int(len(data)),
        "data_file": str(DATA.relative_to(ROOT)).replace("\\", "/"),
        "data_sha256": hashlib.sha256(DATA.read_bytes()).hexdigest(),
        "sklearn_version": sklearn.__version__, "numpy_version": np.__version__,
        "cv": "RepeatedKFold(5 splits x 3 repeats)", "metrics": results,
        "improvement_over_baseline": round(gain, 3),
    }
    (OUT / "metadata.json").write_text(json.dumps(meta, indent=2), encoding="utf-8")

    flagged = risk[risk["needs_review"]]
    lines = [
        "# Rent model v2: evaluation report", "",
        f"Trained {meta['trained_at']} on **{len(data)} listings** with a price "
        f"(from `{meta['data_file']}`).", "",
        "## Cross-validated accuracy (5-fold x 3 repeats)", "",
        "| Model | MAE (Rs) | +/- | MAPE | R2 |", "|---|---|---|---|---|",
    ]
    for name, r in results.items():
        mark = " **(selected)**" if name == best else ""
        lines.append(f"| {name}{mark} | {r['mae']:.0f} | {r['mae_std']:.0f} | {r['mape']:.1%} | {r['r2']:.2f} |")
    lines += [
        "", f"The selected model's error is **{gain:.0%} lower** than just using the city's median rent.",
        "", "## How to read this",
        f"- On a new listing the model is typically off by about Rs {results[best]['mae']:.0f} per month.",
        "- With ~200 listings this is a first honest model, not a final one. Accuracy should improve as "
        "more listings (and room-level prices) are collected.",
        "- MAE = mean absolute error. MAPE = mean percentage error. R2 = share of price variation explained.",
        "", "## Listing screening (replaces the old fake detector)",
        "There are no fake/real labels in the data, so no fraud classifier is trained. Instead every "
        "listing is compared with the price the model expects for it (predicted without seeing that listing).",
        "", f"- **{len(flagged)} of {len(risk)}** listings are flagged for a moderator to review "
        "(see `listing_risk_report.csv`).",
        "- Flag reasons: price below 60% or above 160% of expected, or few details plus not verified.",
        "- A flag is a reason to check a listing, not proof that it is fake.",
        "", "## Reproduce", "```", "python dataset/clean_pg_excel.py", "python ai-models/train_pg_models.py", "```",
    ]
    (OUT / "model_report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"Saved model, metadata and reports to {OUT.relative_to(ROOT)}  |  flagged listings: {len(flagged)}")


if __name__ == "__main__":
    main()
