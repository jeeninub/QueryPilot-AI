"""The demo t-shirt store: same rows every time, on SQLite or MySQL.

Usage: python -m querypilot.demo_data [DATABASE_URL]
With no URL it (re)creates the SQLite file the app uses by default.
"""

import random
import sys
from pathlib import Path

from sqlalchemy import (
    CheckConstraint,
    Column,
    ForeignKey,
    Integer,
    MetaData,
    Numeric,
    String,
    Table,
    UniqueConstraint,
    create_engine,
)
from sqlalchemy.engine import Engine

from querypilot.config import DEMO_DB

# "Van Huesen" is misspelled in the source dataset. It is kept on purpose: people
# type "Van Heusen", and the assistant has to map that to the stored value.
BRANDS = ["Van Huesen", "Levi", "Nike", "Adidas"]
COLORS = ["Red", "Blue", "Black", "White"]
SIZES = ["XS", "S", "M", "L", "XL"]

metadata = MetaData()
t_shirts = Table(
    "t_shirts",
    metadata,
    Column("t_shirt_id", Integer, primary_key=True),
    Column("brand", String(30), nullable=False),
    Column("color", String(20), nullable=False),
    Column("size", String(5), nullable=False),
    Column("price", Integer, nullable=False),
    Column("stock_quantity", Integer, nullable=False),
    UniqueConstraint("brand", "color", "size"),
)
discounts = Table(
    "discounts",
    metadata,
    Column("discount_id", Integer, primary_key=True),
    Column("t_shirt_id", ForeignKey("t_shirts.t_shirt_id"), nullable=False, unique=True),
    Column("pct_discount", Numeric(5, 2), nullable=False),
    CheckConstraint("pct_discount BETWEEN 0 AND 100"),
)


def demo_rows() -> tuple[list[dict], list[dict]]:
    rng = random.Random(42)
    combos = [(b, c, s) for b in BRANDS for c in COLORS for s in SIZES]
    combos = sorted(rng.sample(combos, 72))  # a few combinations are not stocked
    shirts = [
        {
            "t_shirt_id": i,
            "brand": brand,
            "color": color,
            "size": size,
            "price": rng.randint(10, 50),
            # some items are sold out, so "in stock" questions mean something
            "stock_quantity": 0 if rng.random() < 0.08 else rng.randint(5, 100),
        }
        for i, (brand, color, size) in enumerate(combos, start=1)
    ]
    on_sale = sorted(rng.sample([s["t_shirt_id"] for s in shirts], 18))
    offers = [
        {
            "discount_id": i,
            "t_shirt_id": shirt_id,
            "pct_discount": rng.choice([5, 10, 15, 20, 25, 30, 50]),
        }
        for i, shirt_id in enumerate(on_sale, start=1)
    ]
    return shirts, offers


def seed(engine: Engine) -> None:
    """Create and fill the demo tables. Refuses to touch tables that already exist."""
    shirts, offers = demo_rows()
    with engine.begin() as conn:
        metadata.create_all(conn, checkfirst=False)
        conn.execute(t_shirts.insert(), shirts)
        conn.execute(discounts.insert(), offers)


def build_sqlite(path: Path = DEMO_DB) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.unlink(missing_ok=True)
    engine = create_engine(f"sqlite:///{path}")
    seed(engine)
    engine.dispose()
    return path


if __name__ == "__main__":
    if len(sys.argv) > 1:
        seed(create_engine(sys.argv[1]))
        print("Demo tables created.")
    else:
        print(f"Demo database written to {build_sqlite()}")
