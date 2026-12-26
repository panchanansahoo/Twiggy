"""Exercise public HTTP boundaries with the seeded assessment catalog."""

import pytest
from httpx import AsyncClient

from tests.cart.test_cart import ITEMS, add, blocked, login, view
from tests.orders.helpers import PREVIEW

pytestmark = pytest.mark.integration


async def test_weaker_conversation_diet(client: AsyncClient) -> None:
    await login(client, diet="jain")
    blocked(await add(client, additional_diet="nonveg"), "DIET_VIOLATION")
    assert not (await view(client))["items"]
    assert (await add(client, "D0005", additional_diet="veg")).status_code == 200
    assert (await view(client))["effective_diet"] == "jain"


async def test_multiple_allergens(client: AsyncClient) -> None:
    await login(client, allergens=[" SoYa ", " peanuts "])
    blocked(await add(client, "D0003", additional_allergens=["TREE nuts"]), "ALLERGEN_CONFLICT")
    blocked(await add(client, "D0010"), "ALLERGEN_CONFLICT")
    snapshot = await view(client)
    assert set(snapshot["excluded_allergens"]) == {"peanut", "tree_nut", "soy"}
    assert not snapshot["items"]


async def test_allergic_replacement(client: AsyncClient) -> None:
    await login(client, allergens=["PeAnUtS"])
    assert (await add(client)).status_code == 200
    before = await view(client)
    path = f"{ITEMS}/{before['items'][0]['id']}"
    blocked(await client.patch(path, json={"dish_id": "D0010"}), "ALLERGEN_CONFLICT")
    assert await view(client) == before
    assert (await client.post(PREVIEW)).json()["items"][0]["dish_id"] == "D0001"


@pytest.mark.parametrize("budget", [343, 342])
async def test_rupee_boundary(client: AsyncClient, budget: int) -> None:
    await login(client, budget=budget)
    result = await add(client)
    if budget == 342:
        blocked(result, "BUDGET_EXCEEDED")
        assert not (await view(client))["items"]
        return
    assert result.status_code == 200
    assert (await client.post(PREVIEW)).json()["total_paise"] == 34300


async def test_edit_budget(client: AsyncClient) -> None:
    await login(client, budget=600)
    before = (await add(client, order_budget=350)).json()
    path = f"{ITEMS}/{before['items'][0]['id']}"
    blocked(await client.patch(path, json={"quantity": 2}), "BUDGET_EXCEEDED")
    assert await view(client) == before
    cheaper = await client.patch(path, json={"dish_id": "D0005"})
    assert cheaper.status_code == 200
    after = await view(client)
    assert after["total_paise"] == 28600 < before["total_paise"]
    assert after["order_budget_paise"] == 35000
    assert (await client.post(PREVIEW)).json()["total_paise"] == 28600
