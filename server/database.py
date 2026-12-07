import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path

DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[1] / "data" / "wallet.sqlite3"
# Keep paise values exact when the React client reads them as JSON numbers.
MAX_BALANCE_PAISE = 2**53 - 1


def connect(path: Path) -> closing[sqlite3.Connection]:
    return closing(sqlite3.connect(path, isolation_level=None))


@contextmanager
def write_transaction(path: Path) -> Iterator[sqlite3.Connection]:
    with connect(path) as connection, connection:
        # Obtain the write lock before reading balances used by an update.
        connection.execute("BEGIN IMMEDIATE")
        yield connection


def initialize_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with write_transaction(path) as connection:
        connection.execute(f"""
            CREATE TABLE IF NOT EXISTS accounts (
                account_id TEXT NOT NULL PRIMARY KEY,
                balance_paise INTEGER NOT NULL CHECK (
                    typeof(balance_paise) = 'integer'
                    AND balance_paise BETWEEN 0 AND {MAX_BALANCE_PAISE}
                )
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS idempotency_keys (
                key TEXT NOT NULL PRIMARY KEY,
                request_signature TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                response_body TEXT NOT NULL
            )
        """)
