from collections.abc import Callable
from json import dumps
from pathlib import Path
from sqlite3 import Connection
from typing import Annotated, TypeVar

from fastapi import Header, HTTPException, Response, status
from pydantic import BaseModel

from .database import write_transaction

IdempotencyKey = Annotated[
    str | None, Header(alias="Idempotency-Key", min_length=1, max_length=255, pattern=r"^[!-~]+$")
]
Result = TypeVar("Result", bound=BaseModel)


def execute_write(
    path: Path,
    key: str | None,
    request_parts: tuple[str | int, ...],
    operation: Callable[[Connection], Result],
    status_code: int = status.HTTP_200_OK,
) -> Result | Response:
    with write_transaction(path) as connection:
        if key is None:
            return operation(connection)

        signature = dumps(request_parts, separators=(",", ":"))
        stored = connection.execute(
            "SELECT request_signature, status_code, response_body FROM idempotency_keys WHERE key = ?",
            (key,),
        ).fetchone()
        if stored is not None:
            saved_signature, saved_status, saved_body = stored
            if signature != saved_signature:
                raise HTTPException(
                    status_code=status.HTTP_409_CONFLICT,
                    detail="This idempotency key was already used for a different request.",
                )
            return Response(
                saved_body,
                status_code=saved_status,
                media_type="application/json",
                headers={"Idempotency-Replayed": "true"},
            )

        # Record business refusals after rolling back any effects of the operation.
        connection.execute("SAVEPOINT wallet_operation")
        try:
            body = operation(connection).model_dump_json()
        except HTTPException as error:
            if not 400 <= error.status_code < 500:
                raise
            connection.execute("ROLLBACK TO wallet_operation")
            status_code = error.status_code
            body = dumps({"detail": error.detail}, separators=(",", ":"))
        connection.execute("RELEASE wallet_operation")

        connection.execute(
            """
            INSERT INTO idempotency_keys (key, request_signature, status_code, response_body)
            VALUES (?, ?, ?, ?)
            """,
            (key, signature, status_code, body),
        )
        return Response(body, status_code=status_code, media_type="application/json")
