
"""One-time bootstrap for a NEW, EMPTY local development database."""

from sqlalchemy import create_engine, inspect, text
from dotenv import load_dotenv
import os

load_dotenv()

from app.database import Base
import app.models  # Registers all SQLAlchemy models

engine = create_engine(os.environ["DATABASE_URL"])

base_tables = [
    "users",
    "assignments",
    "rubrics",
    "test_cases",
    "reference_solutions",
]

with engine.connect() as conn:
    existing = inspect(conn).get_table_names()

if existing:
    raise RuntimeError(
        f"Database is not empty: {existing}. "
        "Bootstrap stopped to protect existing data."
    )

# Create only the original foundational tables.
Base.metadata.create_all(
    bind=engine,
    tables=[Base.metadata.tables[name] for name in base_tables],
)

# The later authentication migration adds this column.
# Remove it here so that migration can run normally.
with engine.begin() as conn:
    conn.execute(
        text("ALTER TABLE users DROP COLUMN is_active")
    )

print("Foundational database tables created successfully.")
print("Next: python -m alembic upgrade head")
