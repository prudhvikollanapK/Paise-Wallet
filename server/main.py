from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from os import getenv
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, Response, status
from pydantic import BaseModel, Field, StringConstraints

if __package__:
    from . import database, idempotency
else:
    import database
    import idempotency

PositivePaise = Annotated[int, Field(strict=True, gt=0, le=database.MAX_BALANCE_PAISE)]
AccountCode = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9]{8}$", to_upper=True)]
AccountReference = UUID | AccountCode


class AccountBalance(BaseModel):
    account_id: UUID
    account_code: AccountCode
    balance_paise: int


class DepositRequest(BaseModel):
    amount_paise: PositivePaise


class TransferRequest(BaseModel):
    from_account_id: AccountReference
    to_account_id: AccountReference
    amount_paise: PositivePaise


class TransferResult(BaseModel):
    from_account: AccountBalance
    to_account: AccountBalance


def credited_balance(balance_paise: int, amount_paise: int) -> int:
    new_balance = balance_paise + amount_paise
    if new_balance > database.MAX_BALANCE_PAISE:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="The account balance would exceed the supported limit.",
        )
    return new_balance


def find_account(connection: Connection, reference: AccountReference) -> AccountBalance | None:
    column = "account_id" if isinstance(reference, UUID) else "account_code"
    row = connection.execute(
        f"SELECT account_id, account_code, balance_paise FROM accounts WHERE {column} = ?",
        (str(reference),),
    ).fetchone()
    if row is not None:
        return AccountBalance(account_id=row[0], account_code=row[1], balance_paise=row[2])
    return None


def require_account(account: AccountBalance | None, reference: AccountReference) -> AccountBalance:
    if account is None:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"Account {reference} was not found.",
        )
    return account


def account_identity(account: AccountBalance | None, reference: AccountReference) -> str:
    return str(account.account_id if account is not None else reference)


def update_balance(connection: Connection, account_id: UUID, balance_paise: int) -> None:
    connection.execute(
        "UPDATE accounts SET balance_paise = ? WHERE account_id = ?",
        (balance_paise, str(account_id)),
    )


def create_app(database_path: str | Path | None = None, *, api_prefix: str = "") -> FastAPI:
    path = Path(database_path or getenv("WALLET_DB_PATH") or database.DEFAULT_DATABASE_PATH)
    path = path.expanduser().resolve()

    @asynccontextmanager
    async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
        database.initialize_database(path)
        yield

    app = FastAPI(
        title="Wallet API",
        lifespan=lifespan,
        docs_url=f"{api_prefix}/docs",
        openapi_url=f"{api_prefix}/openapi.json",
        redoc_url=f"{api_prefix}/redoc",
        swagger_ui_oauth2_redirect_url=f"{api_prefix}/docs/oauth2-redirect",
    )

    @app.post(f"{api_prefix}/accounts", status_code=status.HTTP_201_CREATED, response_model=AccountBalance)
    def create_account(idempotency_key: idempotency.IdempotencyKey = None) -> AccountBalance | Response:
        with database.write_transaction(path) as connection:
            def insert() -> AccountBalance:
                account_id = uuid4()
                code = database.allocate_account_code(connection)
                connection.execute(
                    "INSERT INTO accounts (account_id, account_code, balance_paise) VALUES (?, ?, 0)",
                    (str(account_id), code),
                )
                return AccountBalance(account_id=account_id, account_code=code, balance_paise=0)

            return idempotency.execute_write(
                connection, idempotency_key, ("/accounts",), insert, status.HTTP_201_CREATED
            )

    @app.get(f"{api_prefix}/accounts/{{account_id}}/balance")
    def read_balance(account_id: AccountReference) -> AccountBalance:
        with database.connect(path) as connection:
            return require_account(find_account(connection, account_id), account_id)

    @app.post(f"{api_prefix}/accounts/{{account_id}}/deposit", response_model=AccountBalance)
    def deposit(
        account_id: AccountReference, request: DepositRequest,
        idempotency_key: idempotency.IdempotencyKey = None,
    ) -> AccountBalance | Response:
        with database.write_transaction(path) as connection:
            found = find_account(connection, account_id)
            identity = account_identity(found, account_id)

            def apply_deposit() -> AccountBalance:
                account = require_account(found, account_id)
                balance_paise = credited_balance(account.balance_paise, request.amount_paise)
                update_balance(connection, account.account_id, balance_paise)
                return account.model_copy(update={"balance_paise": balance_paise})

            operation = ("/accounts/{account_id}/deposit", identity, request.amount_paise)
            return idempotency.execute_write(connection, idempotency_key, operation, apply_deposit)

    @app.post(f"{api_prefix}/transfers", response_model=TransferResult)
    def transfer(
        request: TransferRequest, idempotency_key: idempotency.IdempotencyKey = None
    ) -> TransferResult | Response:
        from_id = request.from_account_id
        to_id = request.to_account_id
        with database.write_transaction(path) as connection:
            found_from = find_account(connection, from_id)
            found_to = find_account(connection, to_id)
            from_identity = account_identity(found_from, from_id)
            to_identity = account_identity(found_to, to_id)

            def apply_transfer() -> TransferResult:
                if from_identity == to_identity:
                    raise HTTPException(status_code=422, detail="Choose two different accounts.")

                sender = require_account(found_from, from_id)
                recipient = require_account(found_to, to_id)
                if sender.balance_paise < request.amount_paise:
                    raise HTTPException(
                        status_code=status.HTTP_409_CONFLICT,
                        detail="Insufficient funds.",
                    )

                from_balance = sender.balance_paise - request.amount_paise
                to_balance = credited_balance(recipient.balance_paise, request.amount_paise)
                update_balance(connection, sender.account_id, from_balance)
                update_balance(connection, recipient.account_id, to_balance)

                return TransferResult(
                    from_account=sender.model_copy(update={"balance_paise": from_balance}),
                    to_account=recipient.model_copy(update={"balance_paise": to_balance}),
                )

            operation = ("/transfers", from_identity, to_identity, request.amount_paise)
            return idempotency.execute_write(connection, idempotency_key, operation, apply_transfer)

    return app


app = create_app()
