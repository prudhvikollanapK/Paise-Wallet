from unittest import IsolatedAsyncioTestCase

from httpx import ASGITransport, AsyncClient

from server.main import create_app


class TransferTests(IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        self.client = await self.enterAsyncContext(
            AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test")
        )
        self.sender = await self.create_account()
        self.recipient = await self.create_account()

        response = await self.client.post(
            f"/accounts/{self.sender}/deposit", json={"amount_paise": 500}
        )
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.json()["balance_paise"], 500)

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

    async def test_successful_transfer_updates_both_balances(self) -> None:
        response = await self.client.post(
            "/transfers",
            json={
                "from_account_id": self.sender,
                "to_account_id": self.recipient,
                "amount_paise": 500,
            },
        )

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
        response = await self.client.post(
            "/transfers",
            json={
                "from_account_id": self.sender,
                "to_account_id": self.recipient,
                "amount_paise": 501,
            },
        )

        self.assertEqual(response.status_code, 409)
        self.assertEqual(response.json(), {"detail": "Insufficient funds."})
        await self.assert_balance(self.sender, 500)
        await self.assert_balance(self.recipient, 0)
