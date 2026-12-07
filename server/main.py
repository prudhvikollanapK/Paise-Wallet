from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from os import getenv
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Response, status
from pydantic import BaseModel, Field

from .database import (
    DEFAULT_DATABASE_PATH,
    MAX_BALANCE_PAISE,
    connect,
    initialize_database,
)
from .idempotency import IdempotencyKey, execute_write

PositivePaise = Annotated[int, Field(strict=True, gt=0, le=MAX_BALANCE_PAISE)]


class AccountBalance(BaseModel):
    account_id: UUID
    balance_paise: int


class DepositRequest(BaseModel):
    amount_paise: PositivePaise


class TransferRequest(BaseModel):
    from_account_id: UUID
    to_account_id: UUID
    amount_paise: PositivePaise


class TransferResult(BaseModel):
    from_account: AccountBalance
    to_account: AccountBalance


def credited_balance(balance_paise: int, amount_paise: int) -> int:
    new_balance = balance_paise + amount_paise
    if new_balance > MAX_BALANCE_PAISE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The account balance would exceed the supported limit.",
        )
    return new_balance


def existing_balance(connection: Connection, account_id: UUID) -> int:
    row = connection.execute(
        "SELECT balance_paise FROM accounts WHERE account_id = ?", (str(account_id),)
    ).fetchone()
    if row is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {account_id} was not found.",
        )
    return row[0]


def update_balance(connection: Connection, account_id: UUID, balance_paise: int) -> None:
    connection.execute(
        "UPDATE accounts SET balance_paise = ? WHERE account_id = ?",
        (balance_paise, str(account_id)),
    )


def create_app(database_path: str | Path | None = None) -> FastAPI:
    path = Path(database_path or getenv("WALLET_DB_PATH") or DEFAULT_DATABASE_PATH)
    path = path.expanduser().resolve()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        initialize_database(path)
        yield

    app = FastAPI(title="Wallet API", lifespan=lifespan)

    @app.post("/accounts", status_code=status.HTTP_201_CREATED, response_model=AccountBalance)
    def create_account(idempotency_key: IdempotencyKey = None) -> AccountBalance | Response:
        def insert(connection: Connection) -> AccountBalance:
            account_id = uuid4()
            connection.execute(
                "INSERT INTO accounts (account_id, balance_paise) VALUES (?, 0)",
                (str(account_id),),
            )
            return AccountBalance(account_id=account_id, balance_paise=0)

        return execute_write(path, idempotency_key, ("/accounts",), insert, status.HTTP_201_CREATED)

    @app.get("/accounts/{account_id}/balance")
    def read_balance(account_id: UUID) -> AccountBalance:
        with connect(path) as connection:
            balance_paise = existing_balance(connection, account_id)
        return AccountBalance(account_id=account_id, balance_paise=balance_paise)

    @app.post("/accounts/{account_id}/deposit", response_model=AccountBalance)
    def deposit(
        account_id: UUID, request: DepositRequest, idempotency_key: IdempotencyKey = None
    ) -> AccountBalance | Response:
        def apply_deposit(connection: Connection) -> AccountBalance:
            current_balance = existing_balance(connection, account_id)
            balance_paise = credited_balance(current_balance, request.amount_paise)
            update_balance(connection, account_id, balance_paise)
            return AccountBalance(account_id=account_id, balance_paise=balance_paise)

        operation = ("/accounts/{account_id}/deposit", str(account_id), request.amount_paise)
        return execute_write(path, idempotency_key, operation, apply_deposit)

    @app.post("/transfers", response_model=TransferResult)
    def transfer(request: TransferRequest, idempotency_key: IdempotencyKey = None) -> TransferResult | Response:
        from_id = request.from_account_id
        to_id = request.to_account_id

        def apply_transfer(connection: Connection) -> TransferResult:
            if from_id == to_id:
                raise HTTPException(status_code=422, detail="Choose two different accounts.")

            from_balance = existing_balance(connection, from_id)
            to_balance = existing_balance(connection, to_id)
            if from_balance < request.amount_paise:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Insufficient funds.",
                )

            from_balance -= request.amount_paise
            to_balance = credited_balance(to_balance, request.amount_paise)
            update_balance(connection, from_id, from_balance)
            update_balance(connection, to_id, to_balance)

            return TransferResult(
                from_account=AccountBalance(account_id=from_id, balance_paise=from_balance),
                to_account=AccountBalance(account_id=to_id, balance_paise=to_balance),
            )

        operation = ("/transfers", str(from_id), str(to_id), request.amount_paise)
        return execute_write(path, idempotency_key, operation, apply_transfer)

    return app


app = create_app()
