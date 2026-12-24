
from pathlib import Path
import pandas as pd

PROJECT = Path(__file__).resolve().parent.parent
DATA = PROJECT / "data" / "raw"

files = [
    "orders.csv",
    "customers.csv",
    "stores.csv",
    "riders.csv",
    "experiment_assignment.csv"
]

for file in files:
    path = DATA / file
    print(f"\nChecking: {file}")

    if path.exists():
        df = pd.read_csv(path)

        print("Rows:", len(df))
        print("Columns:", list(df.columns))

        print("Missing values by column:")
        print(df.isnull().sum()[df.isnull().sum() > 0])

        if file == "orders.csv":
            print("\nOrder status counts:")
            print(df["status"].value_counts(dropna=False))

            print("\nDuplicate order IDs:")
            print(df["order_id"].duplicated().sum())

    else:
        print("FILE NOT FOUND!")
            print("\nExact duplicate rows:")
            print(df.duplicated().sum())