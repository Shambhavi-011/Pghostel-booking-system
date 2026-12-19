# Rent model v2: evaluation report

Trained 2026-12-19T23:46:42 on **215 listings** with a price (from `dataset/pghostelexcelnew.xlsx`).

## Cross-validated accuracy (5-fold x 3 repeats)

| Model | MAE (Rs) | +/- | MAPE | R2 |
|---|---|---|---|---|
| baseline_city_median | 1419 | 155 | 23.2% | 0.18 |
| ridge | 1063 | 105 | 17.0% | 0.56 |
| random_forest | 1011 | 124 | 16.7% | 0.56 |
| gradient_boosting **(selected)** | 1001 | 142 | 15.8% | 0.59 |

The selected model's error is **29% lower** than just using the city's median rent.

## How to read this
- On a new listing the model is typically off by about Rs 1001 per month.
- With ~200 listings this is a first honest model, not a final one. Accuracy should improve as more listings (and room-level prices) are collected.
- MAE = mean absolute error. MAPE = mean percentage error. R2 = share of price variation explained.

## Listing screening (replaces the old fake detector)
There are no fake/real labels in the data, so no fraud classifier is trained. Instead every listing is compared with the price the model expects for it (predicted without seeing that listing).

- **12 of 215** listings are flagged for a moderator to review (see `listing_risk_report.csv`).
- Flag reasons: price below 60% or above 160% of expected, or few details plus not verified.
- A flag is a reason to check a listing, not proof that it is fake.

## Reproduce
```
python dataset/clean_pg_excel.py
python ai-models/train_pg_models.py
```
