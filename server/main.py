from threading import Lock
from typing import Annotated
from uuid import UUID, uuid4

from fastapi import FastAPI, HTTPException, status
from pydantic import BaseModel, Field

# Keep paise values exact when the React client reads them as JSON numbers.
MAX_BALANCE_PAISE = 2**53 - 1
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


def create_app() -> FastAPI:
    app = FastAPI(title="Wallet API")
    balances: dict[UUID, int] = {}
    lock = Lock()

    def existing_balance(account_id: UUID) -> int:
        if account_id not in balances:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail=f"Account {account_id} was not found.",
            )
        return balances[account_id]

    @app.post("/accounts", status_code=status.HTTP_201_CREATED)
    def create_account() -> AccountBalance:
        account_id = uuid4()
        with lock:
            balances[account_id] = 0
        return AccountBalance(account_id=account_id, balance_paise=0)

    @app.get("/accounts/{account_id}/balance")
    def read_balance(account_id: UUID) -> AccountBalance:
        with lock:
            balance_paise = existing_balance(account_id)
        return AccountBalance(account_id=account_id, balance_paise=balance_paise)

    @app.post("/accounts/{account_id}/deposit")
    def deposit(account_id: UUID, request: DepositRequest) -> AccountBalance:
        with lock:
            current_balance = existing_balance(account_id)
            balance_paise = credited_balance(current_balance, request.amount_paise)
            balances[account_id] = balance_paise
        return AccountBalance(account_id=account_id, balance_paise=balance_paise)

    @app.post("/transfers")
    def transfer(request: TransferRequest) -> TransferResult:
        from_id = request.from_account_id
        to_id = request.to_account_id
        if from_id == to_id:
            raise HTTPException(
                status_code=422,
                detail="Choose two different accounts.",
            )

        with lock:
            from_balance = existing_balance(from_id)
            to_balance = existing_balance(to_id)
            if from_balance < request.amount_paise:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="Insufficient funds.",
                )

            from_balance -= request.amount_paise
            to_balance = credited_balance(to_balance, request.amount_paise)
            balances[from_id] = from_balance
            balances[to_id] = to_balance

        return TransferResult(
            from_account=AccountBalance(account_id=from_id, balance_paise=from_balance),
            to_account=AccountBalance(account_id=to_id, balance_paise=to_balance),
        )

    return app


app = create_app()
