from typing import Any

from httpx import AsyncClient, Response

PREVIEW = "/api/orders/preview"
PLACE = "/api/orders/place"
CART = "/api/cart"
ITEMS = CART + "/items"


async def login(client: AsyncClient, **overrides: object) -> str:
    data = {"city": "Bengaluru", "diet": "veg", "allergens": [], "budget": 3000, **overrides}
    result = await client.post("/api/eval/token", json=data)
    assert result.status_code == 200
    header = "Bearer " + str(result.json()["token"])
    client.headers["Authorization"] = header
    return header


def key(name: str | None) -> dict[str, str]:
    return {"Idempotency-Key": name} if name else {}


async def start(
    client: AsyncClient, count: int = 1, request_key: str | None = None
) -> dict[str, Any]:
    await login(client)
    cart = await client.post(ITEMS, json={"dish_id": "D0001", "quantity": count})
    assert cart.status_code == 200, cart.text
    response = await client.post(PREVIEW, json={"expected_version": 1}, headers=key(request_key))
    assert response.status_code == 200, response.text
    result: dict[str, Any] = response.json()
    return result


async def place(
    client: AsyncClient, p: dict[str, Any], retry: str | None = None, **extra: object
) -> Response:
    return await client.post(
        PLACE, headers=key(retry), json={"confirmation_id": p["confirmation_id"], **extra}
    )


def denial(response: Response, *codes: str) -> None:
    assert response.status_code in (404, 409, 422), response.text
    assert response.json()["error"]["code"] in codes
    assert response.json()["error"]["request_id"] == response.headers["x-request-id"]
