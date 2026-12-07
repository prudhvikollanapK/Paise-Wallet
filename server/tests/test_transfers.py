from asyncio import gather
from collections import Counter
from contextlib import AsyncExitStack
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import IsolatedAsyncioTestCase

from httpx import ASGITransport, AsyncClient, Response

from server.main import create_app


class TransferTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.database_path = Path(self.enterContext(TemporaryDirectory())) / "wallet.sqlite3"
        self.running_apps = await self.enterAsyncContext(AsyncExitStack())
        self.client = await self.start_app()
        self.sender = await self.create_account()
        self.recipient = await self.create_account()

        response = await self.client.post(
            f"/accounts/{self.sender}/deposit", json={"amount_paise": 500}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["balance_paise"], 500)

    async def start_app(self) -> AsyncClient:
        app = create_app(self.database_path)
        await self.running_apps.enter_async_context(app.router.lifespan_context(app))
        return await self.running_apps.enter_async_context(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )

    async def create_account(self) -> str:
        response = await self.client.post("/accounts")
        self.assertEqual(response.status_code, 201)
        account = response.json()
        self.assertEqual(account["balance_paise"], 0)
        return account["account_id"]

    async def assert_balance(self, account_id: str, expected_paise: int) -> None:
        response = await self.client.get(f"/accounts/{account_id}/balance")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(), {"account_id": account_id, "balance_paise": expected_paise}
        )

    async def send_transfer(
        self, amount_paise: int, client: AsyncClient | None = None, *, key: str | None = None
    ) -> Response:
        client = client or self.client
        return await client.post(
            "/transfers",
            json={
                "from_account_id": self.sender,
                "to_account_id": self.recipient,
                "amount_paise": amount_paise,
            },
            headers={"Idempotency-Key": key} if key is not None else None,
        )

    async def test_successful_transfer_updates_both_balances(self) -> None:
        response = await self.send_transfer(500)

        self.assertEqual(response.status_code, 200)
        self.assertEqual(
            response.json(),
            {
                "from_account": {"account_id": self.sender, "balance_paise": 0},
                "to_account": {"account_id": self.recipient, "balance_paise": 500},
            },
        )
        await self.assert_balance(self.sender, 0)
        await self.assert_balance(self.recipient, 500)

    async def test_insufficient_funds_preserves_both_balances(self) -> None:
        response = await self.send_transfer(501)

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"detail": "Insufficient funds."})
        await self.assert_balance(self.sender, 500)
        await self.assert_balance(self.recipient, 0)

    async def test_concurrent_transfers_preserve_total_balance(self) -> None:
        clients = (self.client, await self.start_app())
        responses = await gather(*(
            self.send_transfer(50, clients[index % len(clients)])
            for index in range(20)
        ))

        self.assertEqual(Counter(response.status_code for response in responses), {200: 10, 409: 10})
        await self.assert_balance(self.sender, 0)
        await self.assert_balance(self.recipient, 500)

    async def test_balances_survive_app_restart(self) -> None:
        response = await self.send_transfer(200)
        self.assertEqual(response.status_code, 200)

        await self.running_apps.aclose()
        self.client = await self.start_app()

        await self.assert_balance(self.sender, 300)
        await self.assert_balance(self.recipient, 200)

    async def test_account_and_deposit_replays_keep_original_responses(self) -> None:
        create_headers = {"Idempotency-Key": "create-account"}
        created = await self.client.post("/accounts", headers=create_headers)
        self.assertEqual(created.status_code, 201)
        account_id = created.json()["account_id"]
        path = f"/accounts/{account_id}/deposit"

        deposit_headers = {"Idempotency-Key": "first-deposit"}
        deposited = await self.client.post(path, json={"amount_paise": 100}, headers=deposit_headers)
        self.assertEqual(deposited.status_code, 200)
        later_deposit = await self.client.post(path, json={"amount_paise": 50})
        self.assertEqual(later_deposit.status_code, 200)

        create_replay = await self.client.post("/accounts", headers=create_headers)
        self.assertEqual(create_replay.status_code, 201)
        self.assertEqual(create_replay.json(), created.json())
        self.assertEqual(create_replay.headers["Idempotency-Replayed"], "true")
        deposit_replay = await self.client.post(path, json={"amount_paise": 100}, headers=deposit_headers)
        self.assertEqual(deposit_replay.status_code, 200)
        self.assertEqual(deposit_replay.json(), deposited.json())
        self.assertEqual(deposit_replay.headers["Idempotency-Replayed"], "true")

        other_path = f"/accounts/{self.recipient}/deposit"
        conflict = await self.client.post(other_path, json={"amount_paise": 100}, headers=deposit_headers)
        self.assertEqual(conflict.status_code, 409)
        await self.assert_balance(self.recipient, 0)
        await self.assert_balance(account_id, 150)

    async def test_concurrent_transfer_replays_across_restart(self) -> None:
        clients = (self.client, await self.start_app())
        responses = await gather(*(
            self.send_transfer(200, clients[index % len(clients)], key="one-transfer")
            for index in range(10)
        ))
        for response in responses:
            self.assertEqual(response.status_code, 200)
            self.assertEqual(response.json(), responses[0].json())
        self.assertEqual(sum("Idempotency-Replayed" in response.headers for response in responses), 9)

        await self.running_apps.aclose()
        self.client = await self.start_app()
        replay = await self.send_transfer(200, key="one-transfer")
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.json(), responses[0].json())
        self.assertEqual(replay.headers["Idempotency-Replayed"], "true")

        conflict = await self.send_transfer(100, key="one-transfer")
        self.assertEqual(conflict.status_code, 409)
        self.assertEqual(conflict.json(), {
            "detail": "This idempotency key was already used for a different request."
        })
        await self.assert_balance(self.sender, 300)
        await self.assert_balance(self.recipient, 200)

    async def test_refused_transfer_replays_even_if_funds_arrive_later(self) -> None:
        refused = await self.send_transfer(501, key="refused-transfer")
        self.assertEqual(refused.status_code, 409)
        deposit = await self.client.post(f"/accounts/{self.sender}/deposit", json={"amount_paise": 10})
        self.assertEqual(deposit.status_code, 200)

        replay = await self.send_transfer(501, key="refused-transfer")
        self.assertEqual(replay.status_code, 409)
        self.assertEqual(replay.json(), refused.json())
        self.assertEqual(replay.headers["Idempotency-Replayed"], "true")
        await self.assert_balance(self.sender, 510)
        await self.assert_balance(self.recipient, 0)

        fresh = await self.send_transfer(501, key="new-transfer")
        self.assertEqual(fresh.status_code, 200)
        await self.assert_balance(self.sender, 9)
        await self.assert_balance(self.recipient, 501)
