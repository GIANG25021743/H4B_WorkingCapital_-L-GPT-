# Raw Dataset Directory (Excluded from Git)

Per competition rules, the original raw CSV dataset and seeded SQLite database (`storage/working_capital.db`) are **not committed** to this repository.

## Required Files

Place the 7 source CSV files provided by the organizers into this `data/` directory:

1. `working_capital_cases.csv`
2. `weekly_cashflow_forecast.csv`
3. `accounts_receivable.csv`
4. `accounts_payable.csv`
5. `sales_orders.csv`
6. `credit_file_items.csv`
7. `financing_products.csv`

## Initialize Local SQLite Database

After placing the CSV files in `data/`, run from the repository root:

```powershell
python -m storage.db --seed
python run_app.py
```
