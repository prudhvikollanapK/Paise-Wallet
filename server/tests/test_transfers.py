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

    async def send_transfer(self, amount_paise: int, client: AsyncClient | None = None) -> Response:
        client = client or self.client
        return await client.post(
            "/transfers",
            json={
                "from_account_id": self.sender,
                "to_account_id": self.recipient,
                "amount_paise": amount_paise,
            },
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
