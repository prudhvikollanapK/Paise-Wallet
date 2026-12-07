from asyncio import gather
from collections import Counter
from contextlib import AsyncExitStack, closing
from pathlib import Path
from sqlite3 import connect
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

    async def start_app(self, database_path: Path | None = None, *, api_prefix: str = "") -> AsyncClient:
        app = create_app(database_path or self.database_path, api_prefix=api_prefix)
        await self.running_apps.enter_async_context(app.router.lifespan_context(app))
        return await self.running_apps.enter_async_context(
            AsyncClient(transport=ASGITransport(app=app), base_url="http://test")
        )

    async def create_account(self) -> str:
        response = await self.client.post("/accounts")
        self.assertEqual(response.status_code, 201)
        account = response.json()
        self.assertEqual(account["balance_paise"], 0)
        self.assertRegex(account["account_code"], r"^[A-Z0-9]{8}$")
        return account["account_id"]

    async def assert_balance(self, account_id: str, expected_paise: int) -> dict:
        response = await self.client.get(f"/accounts/{account_id}/balance")
        self.assertEqual(response.status_code, 200)
        balance = response.json()
        self.assertEqual(balance["account_id"], account_id)
        self.assertEqual(balance["balance_paise"], expected_paise)
        self.assertRegex(balance["account_code"], r"^[A-Z0-9]{8}$")
        return balance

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
                "from_account": await self.assert_balance(self.sender, 0),
                "to_account": await self.assert_balance(self.recipient, 500),
            },
        )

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

    async def test_codes_work_for_deposits_lookup_and_transfer_retries(self) -> None:
        sender_code = (await self.assert_balance(self.sender, 500))["account_code"]
        recipient_code = (await self.assert_balance(self.recipient, 0))["account_code"]
        self.assertNotEqual(sender_code, recipient_code)

        deposit = await self.client.post(
            f"/accounts/{sender_code.lower()}/deposit", json={"amount_paise": 50}
        )
        self.assertEqual(deposit.status_code, 200)
        sent = await self.client.post(
            "/transfers",
            json={
                "from_account_id": sender_code.lower(),
                "to_account_id": recipient_code,
                "amount_paise": 200,
            },
            headers={"Idempotency-Key": "switch-reference"},
        )
        self.assertEqual(sent.status_code, 200)

        replay = await self.send_transfer(200, key="switch-reference")
        self.assertEqual(replay.status_code, 200)
        self.assertEqual(replay.headers["Idempotency-Replayed"], "true")
        self.assertEqual(replay.json(), sent.json())

        lookup = await self.client.get(f"/accounts/{recipient_code.lower()}/balance")
        self.assertEqual(lookup.status_code, 200)
        self.assertEqual(lookup.json(), sent.json()["to_account"])
        await self.assert_balance(self.sender, 350)

    async def test_existing_accounts_get_codes_that_survive_restart(self) -> None:
        database_path = self.database_path.with_name("before-codes.sqlite3")
        with closing(connect(database_path)) as connection, connection:
            connection.execute("CREATE TABLE accounts (account_id TEXT PRIMARY KEY, balance_paise INTEGER)")
            connection.executemany("INSERT INTO accounts VALUES (?, ?)", [(self.sender, 75), (self.recipient, 25)])

        upgraded = await self.start_app(database_path)
        sender = await upgraded.get(f"/accounts/{self.sender}/balance")
        recipient = await upgraded.get(f"/accounts/{self.recipient}/balance")
        self.assertEqual(sender.status_code, 200)
        self.assertEqual(recipient.status_code, 200)
        sender_code = sender.json()["account_code"]
        self.assertRegex(sender_code, r"^[A-Z0-9]{8}$")
        self.assertNotEqual(sender_code, recipient.json()["account_code"])
        self.assertEqual(sender.json()["balance_paise"], 75)
        self.assertEqual(recipient.json()["balance_paise"], 25)

        await self.running_apps.aclose()
        restarted = await self.start_app(database_path)
        persisted = await restarted.get(f"/accounts/{sender_code}/balance")
        self.assertEqual(persisted.status_code, 200)
        self.assertEqual(persisted.json(), sender.json())

    async def test_deployed_docs_and_wallet_routes_use_api_prefix(self) -> None:
        client = await self.start_app(api_prefix="/api")

        docs = await client.get("/api/docs")
        self.assertEqual(docs.status_code, 200)
        self.assertIn("/api/openapi.json", docs.text)

        schema = await client.get("/api/openapi.json")
        self.assertEqual(schema.status_code, 200)
        self.assertEqual(set(schema.json()["paths"]), {
            "/api/accounts",
            "/api/accounts/{account_id}/balance",
            "/api/accounts/{account_id}/deposit",
            "/api/transfers",
        })

        account = await client.post("/api/accounts")
        self.assertEqual(account.status_code, 201)
        code = account.json()["account_code"]
        balance = await client.get(f"/api/accounts/{code}/balance")
        self.assertEqual(balance.status_code, 200)
        self.assertEqual(balance.json(), account.json())
