# Latest daily series

Updated 2026-12-29 (UTC) from the live collector. Plain CSV, one row per day / week / month, sorted, so each day's commit shows only the new rows. Full tables in CSV.gz / Parquet and the whole SQLite database: the [`data-latest` release](https://github.com/reclaimchennai/power-map-india/releases/tag/data-latest), refreshed daily.

| File | Rows |
|---|---|
| [`coal_stock_national_daily.csv`](coal_stock_national_daily.csv) | 3,004 |
| [`coal_rakes_daily.csv`](coal_rakes_daily.csv) | 14,044 |
| [`coal_production_daily.csv`](coal_production_daily.csv) | 10,969 |
| [`coal_supply_monthly.csv`](coal_supply_monthly.csv) | 15,812 |
| [`reservoirs_weekly.csv`](reservoirs_weekly.csv) | 4,749 |
| [`rail_loading_daily.csv`](rail_loading_daily.csv) | 342 |
| [`power_auctions.csv`](power_auctions.csv) | 7,436 |

- `coal_stock_national_daily`: CEA Daily Coal Stock Report summed over operating plants. `days_of_coal_at_requirement` = stock of plants that state a requirement ÷ that daily requirement (85% PLF), comparable across the whole record. CEA widened the report on 2021-11-14 (about 27 more plants). Receipt from 2021-09, consumption from 2021-11. Rows with an obvious typo (over 3 Mt and four times the plant's normative stock) are left out.
- `coal_rakes_daily`: CIL's Rakes Data page (FOIS); CIL is the sum of its subsidiaries. Loaded from 2022-03-27.
- `coal_production_daily`: CIL MOC dashboard, on-day production and offtake in thousand tonnes (CIL, subsidiaries, SCCL).
- `coal_supply_monthly`: series names are `<measure>:<entity>`; see `data/coal/coal_supply` in the data dictionary.
- `reservoirs_weekly`: CWC weekly bulletin totals (BCM and % of live capacity), dated by bulletin.
- `rail_loading_daily`: Indian Railways freight loading by commodity group from FOIS RailSAHAY, million tonnes; `Coal and coke` is all coal on rail (Coal India, Singareni, captive and commercial mines, imports from ports). RailSAHAY has no history, so the series starts 2026-11-21 (snapshotted hourly; dated the day loaded).
- `power_auctions`: results of DEEP e-reverse auctions (MSTC, Ministry of Power), one row per request. MSTC prints no price unit; Rs/kWh is inferred from the levels. The average is weighted by MW allotted. The same delivery month is often auctioned again, so do not add requests up. An allotment is the auction outcome, not proof of a signed contract or of delivery.
