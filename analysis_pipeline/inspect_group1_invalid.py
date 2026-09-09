import json
import re
from collections import Counter
from pathlib import Path

import openpyxl

root = Path(r"C:\Users\user\futurem_project")
pattern = re.compile(r"^\d{6}P\d{4}$")
categories = Counter()
values = Counter()
for path in sorted(root.glob("1_*.xlsx")):
    sheet = openpyxl.load_workbook(path, read_only=True, data_only=True).active
    for row in sheet.iter_rows(min_row=3, values_only=True):
        if not any(value not in (None, "") for value in row):
            continue
        lot = "" if row[36] is None else str(row[36]).strip()
        if pattern.fullmatch(lot):
            continue
        if not lot:
            category = "공란"
        elif lot == "성형LOT미정":
            category = "성형LOT미정"
        elif "," in lot and all(pattern.fullmatch(item.strip()) for item in lot.split(",")):
            category = "복수로트"
        else:
            category = "기타형식"
        categories[category] += 1
        values[lot] += 1
print(json.dumps({"categories": categories, "unique_values": len(values), "top_values": values.most_common(20)}, ensure_ascii=False))
