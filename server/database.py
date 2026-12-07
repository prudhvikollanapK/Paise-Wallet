import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from pathlib import Path
from secrets import choice

DEFAULT_DATABASE_PATH = Path(__file__).resolve().parents[1] / "data" / "wallet.sqlite3"
# Keep paise values exact when the React client reads them as JSON numbers.
MAX_BALANCE_PAISE = 2**53 - 1
ACCOUNT_CODE_LENGTH = 8
ACCOUNT_CODE_ALPHABET = "23456789ABCDEFGHJKLMNPQRSTUVWXYZ"


def connect(path: Path) -> closing[sqlite3.Connection]:
    return closing(sqlite3.connect(path, isolation_level=None))


@contextmanager
def write_transaction(path: Path) -> Iterator[sqlite3.Connection]:
    with connect(path) as connection, connection:
        # Obtain the write lock before reading balances used by an update.
        connection.execute("BEGIN IMMEDIATE")
        yield connection


def allocate_account_code(connection: sqlite3.Connection) -> str:
    # The caller holds the write lock through allocation and insertion.
    while True:
        code = "".join(choice(ACCOUNT_CODE_ALPHABET) for _ in range(ACCOUNT_CODE_LENGTH))
        if connection.execute("SELECT 1 FROM accounts WHERE account_code = ?", (code,)).fetchone() is None:
            return code


def initialize_database(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with write_transaction(path) as connection:
        connection.execute(f"""
            CREATE TABLE IF NOT EXISTS accounts (
                account_id TEXT NOT NULL PRIMARY KEY,
                balance_paise INTEGER NOT NULL CHECK (
                    typeof(balance_paise) = 'integer'
                    AND balance_paise BETWEEN 0 AND {MAX_BALANCE_PAISE}
                ),
                account_code TEXT NOT NULL CHECK (length(account_code) = 8 AND account_code NOT GLOB '*[^A-Z0-9]*')
            )
        """)
        columns = {row[1] for row in connection.execute("PRAGMA table_info(accounts)")}
        if "account_code" not in columns:
            connection.execute("""
                ALTER TABLE accounts ADD COLUMN account_code TEXT
                CHECK (length(account_code) = 8 AND account_code NOT GLOB '*[^A-Z0-9]*')
            """)
        connection.execute("CREATE UNIQUE INDEX IF NOT EXISTS accounts_code ON accounts (account_code)")
        for (account_id,) in connection.execute("SELECT account_id FROM accounts WHERE account_code IS NULL").fetchall():
            connection.execute(
                "UPDATE accounts SET account_code = ? WHERE account_id = ?",
                (allocate_account_code(connection), account_id),
            )
        connection.execute("""
            CREATE TABLE IF NOT EXISTS idempotency_keys (
                key TEXT NOT NULL PRIMARY KEY,
                request_signature TEXT NOT NULL,
                status_code INTEGER NOT NULL,
                response_body TEXT NOT NULL
            )
        """)
