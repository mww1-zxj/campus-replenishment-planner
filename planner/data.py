from __future__ import annotations

import csv
import math
import random
from dataclasses import asdict, dataclass
from datetime import date, timedelta
from pathlib import Path


@dataclass(frozen=True)
class Product:
    sku: str
    name: str
    supplier: str
    unit_cents: int
    lead: int
    pack: int
    minimum: int
    opening_stock: int
    fixed_buffer: int
    priority: int
    rush_fee_cents: int
    surge_exposed: int = 0
    delay_exposed: int = 0


@dataclass(frozen=True)
class DailyDemand:
    day: date
    sku: str
    units: int
    known_factor: float = 1.0


PRODUCTS = (
    Product("WATER", "瓶装水", "饮品供应商", 100, 3, 12, 24, 72, 40, 3, 450, 1, 1),
    Product("NOODLE", "泡面", "食品供应商", 200, 3, 6, 12, 38, 24, 3, 500, 1, 0),
    Product("BREAD", "常温面包", "食品供应商", 165, 2, 6, 12, 30, 18, 2, 450),
    Product("TEA", "无糖茶", "饮品供应商", 240, 4, 6, 12, 27, 18, 1, 600, 0, 1),
    Product("TISSUE", "纸巾", "日用品供应商", 265, 4, 4, 8, 24, 12, 2, 500, 1, 1),
    Product("PEN", "中性笔", "日用品供应商", 95, 5, 5, 10, 16, 10, 1, 550, 0, 1),
    Product("PAD", "卫生巾", "日用品供应商", 360, 4, 3, 6, 16, 9, 3, 550, 1, 1),
    Product("SNACK", "饼干", "食品供应商", 140, 3, 6, 12, 28, 18, 1, 450),
)
BASE_DEMAND = dict(zip((p.sku for p in PRODUCTS), (15, 6, 6, 4, 3.5, 2, 2, 5)))
START = date(2026, 8, 24)
HISTORY_DAYS = 42
EVALUATION_DAYS = 84
DEMO_DIR = Path(__file__).resolve().parents[1] / "demo"


def demo_data() -> tuple[tuple[Product, ...], list[DailyDemand]]:
    """Create paired synthetic demand, including an announced exam week."""
    rng = random.Random(20261203)
    records = []
    for index in range(HISTORY_DAYS + EVALUATION_DAYS):
        day = START + timedelta(days=index)
        for product in PRODUCTS:
            base = BASE_DEMAND[product.sku]
            weekend = 0.67 if day.weekday() >= 5 else 1.08
            exam = 1.5 if 76 <= index < 83 and product.sku in {"WATER", "NOODLE", "PEN"} else 1.0
            weekend_noise = rng.gauss(0, max(1.0, base * 0.19))
            units = max(0, round(base * weekend * exam + weekend_noise))
            records.append(DailyDemand(day, product.sku, units, exam))
    return PRODUCTS, records


def write_demo(directory: Path = DEMO_DIR) -> None:
    products, records = demo_data()
    directory.mkdir(parents=True, exist_ok=True)
    for name, rows in (("products.csv", products), ("demand.csv", records)):
        with (directory / name).open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(asdict(rows[0])), lineterminator="\n")
            writer.writeheader()
            writer.writerows(asdict(row) for row in rows)


def read_data(directory: Path) -> tuple[tuple[Product, ...], list[DailyDemand]]:
    with (directory / "products.csv").open(encoding="utf-8-sig", newline="") as handle:
        products = tuple(
            Product(
                row["sku"], row["name"], row["supplier"],
                *(int(row[k]) for k in (
                    "unit_cents", "lead", "pack", "minimum", "opening_stock",
                    "fixed_buffer", "priority", "rush_fee_cents", "surge_exposed", "delay_exposed",
                )),
            )
            for row in csv.DictReader(handle)
        )
    with (directory / "demand.csv").open(encoding="utf-8-sig", newline="") as handle:
        records = [
            DailyDemand(date.fromisoformat(row["day"]), row["sku"], int(row["units"]),
                        float(row["known_factor"]))
            for row in csv.DictReader(handle)
        ]
    return products, records


def validate(products: tuple[Product, ...], records: list[DailyDemand]) -> list[date]:
    codes = {p.sku for p in products}
    if not products or len(codes) != len(products) or "" in codes:
        raise ValueError("商品编码必须唯一且不能为空。")
    for p in products:
        if not (2 <= p.lead <= 30 and p.pack > 0 and p.minimum > 0 and
                p.unit_cents > 0 and 1 <= p.priority <= 5 and
                p.surge_exposed in (0, 1) and p.delay_exposed in (0, 1) and
                min(p.opening_stock, p.fixed_buffer, p.rush_fee_cents) >= 0):
            raise ValueError(f"商品参数无效：{p.sku}")
    dates = sorted({r.day for r in records})
    keys = {(r.day, r.sku) for r in records}
    if len(dates) <= HISTORY_DAYS or (dates[-1] - dates[0]).days + 1 != len(dates):
        raise ValueError("需求日期必须连续且至少有 43 天。")
    if len(keys) != len(records) or keys != {(d, s) for d in dates for s in codes}:
        raise ValueError("每个商品、每天必须恰好一条需求记录，零需求请填 0。")
    if any(r.units < 0 or not math.isfinite(r.known_factor) or r.known_factor <= 0 for r in records):
        raise ValueError("需求必须为非负整数，已知活动倍数必须为正数。")
    return dates
