"""Read-only facts from the claims database that decide which rules apply and who may see what."""
import os
import sqlite3
from datetime import date
from pathlib import Path

from ingestion.config import REPO_DIR


def _rows(sql, values):
    path = Path(os.environ.get("DATA_DIR", REPO_DIR / "data")) / "database" / "lanesure_claims.db"
    connection = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
    connection.row_factory = sqlite3.Row
    try:
        return [dict(row) for row in connection.execute(sql, values)]
    finally:
        connection.close()


def get_claim(claim_no: str) -> dict | None:
    """Only what retrieval needs. Fraud flags and contact details are left out on purpose."""
    rows = _rows("""SELECT c.claim_no, c.policy_no, c.loss_date, c.intimation_date, c.cause, c.loss_city, c.garage_id, c.status,
                           p.start_date, p.customer_id, p.addons
                    FROM claims c JOIN policies p USING (policy_no) WHERE c.claim_no = ?""", (claim_no,))
    return _with_dates(rows[0]) if rows else None


def get_policy(policy_no: str) -> dict | None:
    rows = _rows("SELECT policy_no, customer_id, start_date, addons FROM policies WHERE policy_no = ?", (policy_no,))
    return _with_dates(rows[0]) if rows else None


def get_customer(customer_id: str) -> dict | None:
    rows = _rows("SELECT full_name, phone FROM customers WHERE customer_id = ?", (customer_id,))
    return rows[0] if rows else None


def garage_exists(garage_id: str) -> bool:
    return bool(_rows("SELECT 1 FROM garages WHERE garage_id = ?", (garage_id,)))


def _with_dates(row):
    return {name: date.fromisoformat(value[:10]) if name.endswith("_date") and value else value for name, value in row.items()}
