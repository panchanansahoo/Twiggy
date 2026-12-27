"""Integration tests for collaborative group ordering using real PostgreSQL."""

import asyncio
import json
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit
from uuid import UUID

import httpx
import pytest
from fastapi import FastAPI
from httpx import AsyncClient
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncEngine

from app.models.group import GroupInvite
from tests.loopback import running_api

pytestmark = pytest.mark.integration


async def _token(
    client: AsyncClient,
    *,
    city: str = "Bengaluru",
    diet: str = "nonveg",
    allergens: list[str] | None = None,
    budget: int | None = 5000,
) -> dict[str, str]:
    body: dict[str, Any] = {"city": city, "diet": diet, "allergens": allergens or []}
    if budget is not None:
        body["budget"] = budget
    r = await client.post("/api/eval/token", json=body)
    assert r.status_code == 200, r.text
    return {"Authorization": "Bearer " + r.json()["token"]}


async def test_group_lifecycle_ownership_and_single_cart_isolation(
    client: AsyncClient,
) -> None:
    host = await _token(client, diet="nonveg")
    friend = await _token(client, diet="veg")
    # Put something in host's single-user cart first to prove group ordering never touches it.
    single = await client.post("/api/cart/items", headers=host, json={"dish_id": "D0001"})
    assert single.status_code == 200
    single_cart_id = single.json()["cart_id"]

    created = await client.post("/api/groups", headers=host, json={"title": "Friday lunch"})
    assert created.status_code == 201, created.text
    g = created.json()
    gid = g["group_id"]
    assert g["role"] == "host" and g["status"] == "open"

    # Choose open venue R001.
    r = await client.put(
        f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"}
    )
    assert r.status_code == 200, r.text
    assert r.json()["restaurant"]["id"] == "R001"

    # Host creates invite; friend joins.
    inv = await client.post(
        f"/api/groups/{gid}/invites", headers=host, json={"expires_in_seconds": 3600}
    )
    assert inv.status_code == 201, inv.text
    token = inv.json()["token"]

    joined = await client.post("/api/groups/join", headers=friend, json={"token": token})
    assert joined.status_code == 200, joined.text
    assert joined.json()["role"] == "participant"
    assert len(joined.json()["members"]) == 2

    # Both add D0001 (veg, ₹343). Ownership stays separate per participant.
    h_add = await client.post(
        f"/api/groups/{gid}/items", headers=host, json={"dish_id": "D0001", "quantity": 1}
    )
    assert h_add.status_code == 200, h_add.text
    host_item = next(i for i in h_add.json()["items"] if i["is_mine"])

    f_add = await client.post(
        f"/api/groups/{gid}/items", headers=friend, json={"dish_id": "D0001", "quantity": 2}
    )
    assert f_add.status_code == 200, f_add.text
    state = f_add.json()
    assert len(state["items"]) == 2
    friend_item = next(i for i in state["items"] if i["is_mine"])
    assert friend_item["id"] != host_item["id"]
    assert state["subtotal_paise"] == 3 * 34300
    assert state["total_paise"] == 3 * 34300
    assert state["shared_safety"]["verified_for_all_members"] is True

    # Friend updates own quantity to 1, then checks participant-wise totals.
    upd = await client.patch(
        f"/api/groups/{gid}/items/{friend_item['id']}", headers=friend, json={"quantity": 1}
    )
    assert upd.status_code == 200, upd.text
    totals = {m["is_me"]: m["subtotal_paise"] for m in upd.json()["members"]}
    assert totals == {True: 34300, False: 34300}
    assert upd.json()["total_paise"] == 68600

    # Host locks, previews, and places the final order.
    locked = await client.post(f"/api/groups/{gid}/lock", headers=host)
    assert locked.status_code == 200 and locked.json()["status"] == "locked"

    preview = await client.post(f"/api/groups/{gid}/preview", headers=host)
    assert preview.status_code == 200, preview.text
    p = preview.json()
    assert p["total_paise"] == 68600
    assert p["requires_additional_confirmation"] is False

    placed = await client.post(
        f"/api/groups/{gid}/place",
        headers=host,
        json={"confirmation_id": p["confirmation_id"], "action": "approve"},
    )
    assert placed.status_code == 200, placed.text
    receipt = placed.json()
    assert receipt["status"] == "placed"
    order_id = receipt["order_id"]

    # Order is a genuine tracked order in /api/orders/{id}/track.
    details = await client.get(f"/api/orders/{order_id}", headers=host)
    assert details.status_code == 200
    assert details.json()["safety_certificate"] is None
    track = await client.get(f"/api/orders/{order_id}/track", headers=host)
    assert track.status_code == 200 and track.json()["status"] == "PLACED"

    # Host's single-user cart is completely untouched!
    single_after = await client.get("/api/cart", headers=host)
    assert single_after.status_code == 200
    assert single_after.json()["cart_id"] == single_cart_id
    assert len(single_after.json()["items"]) == 1


async def test_permissions_isolation_and_outsider_404(client: AsyncClient) -> None:
    host = await _token(client)
    part = await _token(client)
    outsider = await _token(client)
    other_city = await _token(client, city="Mumbai")

    gid = (await client.post("/api/groups", headers=host, json={"title": "Team"})).json()[
        "group_id"
    ]
    await client.put(f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"})
    h_item = (
        await client.post(f"/api/groups/{gid}/items", headers=host, json={"dish_id": "D0001"})
    ).json()["items"][0]["id"]
    token = (await client.post(f"/api/groups/{gid}/invites", headers=host, json={})).json()["token"]

    # Wrong city cannot join.
    assert (
        await client.post("/api/groups/join", headers=other_city, json={"token": token})
    ).json()["error"]["code"] == "CITY_MISMATCH"

    # Outsider sees 404.
    assert (await client.get(f"/api/groups/{gid}", headers=outsider)).status_code == 404

    # Participant joins.
    assert (
        await client.post("/api/groups/join", headers=part, json={"token": token})
    ).status_code == 200

    # Participant cannot edit/delete host's item.
    assert (
        await client.patch(f"/api/groups/{gid}/items/{h_item}", headers=part, json={"quantity": 2})
    ).status_code == 403
    assert (
        await client.delete(f"/api/groups/{gid}/items/{h_item}", headers=part)
    ).status_code == 403

    # Participant cannot perform host actions.
    assert (
        await client.put(
            f"/api/groups/{gid}/restaurant", headers=part, json={"restaurant_id": "R001"}
        )
    ).status_code == 403
    assert (
        await client.post(f"/api/groups/{gid}/invites", headers=part, json={})
    ).status_code == 403
    assert (await client.post(f"/api/groups/{gid}/lock", headers=part)).status_code == 403
    assert (await client.post(f"/api/groups/{gid}/preview", headers=part)).status_code == 403
    assert (await client.post(f"/api/groups/{gid}/close", headers=part)).status_code == 403
    assert (
        await client.post(
            f"/api/groups/{gid}/place",
            headers=part,
            json={"confirmation_id": "x" * 32, "action": "approve"},
        )
    ).status_code == 403


async def test_revoked_expired_and_exhausted_invitations(
    client: AsyncClient, seeded_engine: AsyncEngine
) -> None:
    host = await _token(client)
    u1 = await _token(client)
    u2 = await _token(client)

    gid = (await client.post("/api/groups", headers=host, json={"title": "Invites"})).json()[
        "group_id"
    ]

    # Revoked invite.
    rev = (await client.post(f"/api/groups/{gid}/invites", headers=host, json={})).json()
    assert (
        await client.delete(f"/api/groups/{gid}/invites/{rev['invite_id']}", headers=host)
    ).status_code == 200
    r = await client.post("/api/groups/join", headers=u1, json={"token": rev["token"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVITE_REVOKED"

    # Expired invite.
    exp = (
        await client.post(
            f"/api/groups/{gid}/invites", headers=host, json={"expires_in_seconds": 60}
        )
    ).json()
    async with seeded_engine.begin() as conn:
        past = datetime.now(UTC) - timedelta(seconds=10)
        await conn.execute(
            update(GroupInvite)
            .where(GroupInvite.id == UUID(exp["invite_id"]))
            .values(created_at=past - timedelta(minutes=2), expires_at=past)
        )
    r = await client.post("/api/groups/join", headers=u1, json={"token": exp["token"]})
    assert r.status_code == 409 and r.json()["error"]["code"] == "INVITE_EXPIRED"

    # Exhausted max_uses=1 invite.
    one = (
        await client.post(f"/api/groups/{gid}/invites", headers=host, json={"max_uses": 1})
    ).json()
    assert (
        await client.post("/api/groups/join", headers=u1, json={"token": one["token"]})
    ).status_code == 200
    r2 = await client.post("/api/groups/join", headers=u2, json={"token": one["token"]})
    assert r2.status_code == 409 and r2.json()["error"]["code"] == "INVITE_EXHAUSTED"


async def test_personal_and_shared_safety_restrictions(client: AsyncClient) -> None:
    host = await _token(client, diet="nonveg", allergens=[])
    allergic = await _token(client, diet="veg", allergens=["peanuts"])

    gid = (
        await client.post(
            "/api/groups",
            headers=host,
            json={"title": "Safe group", "shared_allergens": ["gluten"]},
        )
    ).json()["group_id"]
    await client.put(f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"})
    token = (await client.post(f"/api/groups/{gid}/invites", headers=host, json={})).json()["token"]
    await client.post("/api/groups/join", headers=allergic, json={"token": token})

    # D0010 contains peanut: host can add it, peanut-allergic participant CANNOT.
    h_add = await client.post(f"/api/groups/{gid}/items", headers=host, json={"dish_id": "D0010"})
    assert h_add.status_code == 200
    # Shared safety MUST NOT claim safe for everyone!
    assert h_add.json()["shared_safety"]["verified_for_all_members"] is False
    assert "Do not assume shared food is safe for everyone" in h_add.json()["shared_safety"]["note"]

    a_blocked = await client.post(
        f"/api/groups/{gid}/items", headers=allergic, json={"dish_id": "D0010"}
    )
    assert a_blocked.status_code == 409
    assert a_blocked.json()["error"]["code"] == "ALLERGEN_CONFLICT"

    # D0002 is nonveg: veg participant CANNOT add it.
    d_blocked = await client.post(
        f"/api/groups/{gid}/items", headers=allergic, json={"dish_id": "D0002"}
    )
    assert d_blocked.status_code == 409
    assert d_blocked.json()["error"]["code"] == "DIET_VIOLATION"

    # Shared allergen (gluten): host CANNOT add D0003 (contains gluten, tree_nut).
    gluten_blocked = await client.post(
        f"/api/groups/{gid}/items", headers=host, json={"dish_id": "D0003"}
    )
    assert gluten_blocked.status_code == 409
    assert gluten_blocked.json()["error"]["code"] == "ALLERGEN_CONFLICT"


async def test_concurrent_edits_and_confirmation_invalidation(client: AsyncClient) -> None:
    host = await _token(client)
    part = await _token(client)

    gid = (await client.post("/api/groups", headers=host, json={"title": "Race"})).json()[
        "group_id"
    ]
    v = (
        await client.put(
            f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"}
        )
    ).json()["version"]
    token = (await client.post(f"/api/groups/{gid}/invites", headers=host, json={})).json()["token"]
    v = (await client.post("/api/groups/join", headers=part, json={"token": token})).json()[
        "version"
    ]

    # Simultaneous optimistic edits with identical expected_version: exactly one wins.
    r1, r2 = await asyncio.gather(
        client.post(
            f"/api/groups/{gid}/items",
            headers=host,
            json={"dish_id": "D0001", "expected_version": v},
        ),
        client.post(
            f"/api/groups/{gid}/items",
            headers=part,
            json={"dish_id": "D0001", "expected_version": v},
        ),
    )
    statuses = sorted([r1.status_code, r2.status_code])
    assert statuses == [200, 409]
    loser = r1 if r1.status_code == 409 else r2
    assert loser.json()["error"]["code"] == "CART_VERSION_CONFLICT"

    # Lock, preview, then unlock + edit -> old confirmation MUST be invalidated!
    await client.post(f"/api/groups/{gid}/lock", headers=host)
    preview = (await client.post(f"/api/groups/{gid}/preview", headers=host)).json()
    await client.post(f"/api/groups/{gid}/unlock", headers=host)
    # Editing while unlocked invalidates confirmation.
    await client.post(f"/api/groups/{gid}/items", headers=part, json={"dish_id": "D0005"})
    await client.post(f"/api/groups/{gid}/lock", headers=host)
    stale = await client.post(
        f"/api/groups/{gid}/place",
        headers=host,
        json={"confirmation_id": preview["confirmation_id"], "action": "approve"},
    )
    assert stale.status_code == 409
    assert stale.json()["error"]["code"] == "INVALID_CONFIRMATION"


async def test_high_value_group_checkout_and_remove_close(client: AsyncClient) -> None:
    host = await _token(client, budget=10000)
    part = await _token(client, budget=10000)

    gid = (await client.post("/api/groups", headers=host, json={"title": "Big feast"})).json()[
        "group_id"
    ]
    await client.put(f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"})
    token = (await client.post(f"/api/groups/{gid}/invites", headers=host, json={})).json()["token"]
    await client.post("/api/groups/join", headers=part, json={"token": token})

    # Combined total: 3 * 343 + 4 * 343 = 7 * 343 = ₹2,401 (> ₹2,000!).
    await client.post(
        f"/api/groups/{gid}/items", headers=host, json={"dish_id": "D0001", "quantity": 3}
    )
    await client.post(
        f"/api/groups/{gid}/items", headers=part, json={"dish_id": "D0001", "quantity": 4}
    )
    await client.post(f"/api/groups/{gid}/lock", headers=host)
    preview = (await client.post(f"/api/groups/{gid}/preview", headers=host)).json()
    assert preview["total_paise"] == 240100
    assert preview["requires_additional_confirmation"] is True

    # Stage 1 returns challenge and places NO order.
    stage1 = await client.post(
        f"/api/groups/{gid}/place",
        headers=host,
        json={"confirmation_id": preview["confirmation_id"], "action": "approve"},
    )
    assert stage1.status_code == 200
    challenge = stage1.json()
    assert challenge["status"] == "additional_confirmation_required"
    assert (await client.get("/api/orders", headers=host)).json()["total"] == 0

    # Wrong amount rejected.
    bad = await client.post(
        f"/api/groups/{gid}/place",
        headers=host,
        json={
            "confirmation_id": preview["confirmation_id"],
            "action": "approve",
            "challenge_id": challenge["challenge_id"],
            "approved_total_paise": 240099,
        },
    )
    assert bad.status_code == 409 and bad.json()["error"]["code"] == "INVALID_CHALLENGE"

    # Stage 2 succeeds and places exactly one order.
    stage2 = await client.post(
        f"/api/groups/{gid}/place",
        headers=host,
        json={
            "confirmation_id": preview["confirmation_id"],
            "action": "approve",
            "challenge_id": challenge["challenge_id"],
            "approved_total_paise": 240100,
        },
    )
    assert stage2.status_code == 200 and stage2.json()["status"] == "placed"
    assert (await client.get("/api/orders", headers=host)).json()["total"] == 1

    # Remove participant + close group flow in a second group.
    g2 = (await client.post("/api/groups", headers=host, json={"title": "Close test"})).json()[
        "group_id"
    ]
    await client.put(f"/api/groups/{g2}/restaurant", headers=host, json={"restaurant_id": "R001"})
    inv2 = (await client.post(f"/api/groups/{g2}/invites", headers=host, json={})).json()
    j2 = (await client.post("/api/groups/join", headers=part, json={"token": inv2["token"]})).json()
    part_member_id = next(m["member_id"] for m in j2["members"] if m["is_me"])
    await client.post(f"/api/groups/{g2}/items", headers=part, json={"dish_id": "D0001"})
    removed = await client.delete(f"/api/groups/{g2}/members/{part_member_id}", headers=host)
    assert removed.status_code == 200
    assert removed.json()["items"] == []
    assert (await client.get(f"/api/groups/{g2}", headers=part)).status_code == 404

    closed = await client.post(f"/api/groups/{g2}/close", headers=host)
    assert closed.status_code == 200 and closed.json()["status"] == "closed"
    assert (
        await client.post("/api/groups/join", headers=part, json={"token": inv2["token"]})
    ).json()["error"]["code"] == "INVITE_REVOKED"


async def test_group_sse_live_sync(group_api: FastAPI) -> None:
    async with running_api(group_api) as url:
        async with httpx.AsyncClient(base_url=url, trust_env=False, timeout=15) as http:
            host = await _token(http)
            part = await _token(http)
            gid = (await http.post("/api/groups", headers=host, json={"title": "SSE"})).json()[
                "group_id"
            ]
            await http.put(
                f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"}
            )
            token = (await http.post(f"/api/groups/{gid}/invites", headers=host, json={})).json()[
                "token"
            ]
            await http.post("/api/groups/join", headers=part, json={"token": token})
            assert urlsplit(url).port is not None

            seen: list[dict[str, Any]] = []
            async with asyncio.timeout(10):
                async with http.stream(
                    "GET", f"/api/groups/{gid}/events", headers=host
                ) as response:
                    assert response.status_code == 200
                    assert response.headers["content-type"].startswith("text/event-stream")
                    added = False
                    async for line in response.aiter_lines():
                        if line.startswith("data: ") and line != "data: {}":
                            payload = json.loads(line[6:])
                            seen.append(payload)
                            if not added:
                                added = True
                                await http.post(
                                    f"/api/groups/{gid}/items",
                                    headers=part,
                                    json={"dish_id": "D0001"},
                                )
                            if len(seen) >= 2:
                                break
            assert len(seen) == 2
            assert seen[0]["items"] == []
            assert len(seen[1]["items"]) == 1
            assert seen[1]["version"] > seen[0]["version"]


async def test_group_checkout_idempotency_recovers_receipt_and_challenge(
    client: AsyncClient,
) -> None:
    host = await _token(client, diet="nonveg", allergens=[], budget=20000)
    created = await client.post("/api/groups", headers=host, json={"title": "Retry Lunch"})
    assert created.status_code == 201
    gid = created.json()["group_id"]
    assert (
        await client.put(
            f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"}
        )
    ).status_code == 200
    # Add 1 item (<= 2000) and test decline retry.
    assert (
        await client.post(
            f"/api/groups/{gid}/items", headers=host, json={"dish_id": "D0001", "quantity": 1}
        )
    ).status_code == 200
    assert (await client.post(f"/api/groups/{gid}/lock", headers=host)).status_code == 200
    preview = (await client.post(f"/api/groups/{gid}/preview", headers=host)).json()
    decline_res = await client.post(
        f"/api/groups/{gid}/place",
        headers={**host, "Idempotency-Key": "grp-decline-1"},
        json={"confirmation_id": preview["confirmation_id"], "action": "decline"},
    )
    assert decline_res.status_code == 200
    assert decline_res.json()["status"] == "declined"
    decline_retry = await client.post(
        f"/api/groups/{gid}/place",
        headers={**host, "Idempotency-Key": "grp-decline-1"},
        json={"confirmation_id": preview["confirmation_id"], "action": "decline"},
    )
    assert decline_retry.status_code == 200
    assert decline_retry.json()["status"] == "declined"

    # High-value (> 2000): stage-1 retry recovers challenge; stage-2 retry recovers receipt.
    assert (await client.post(f"/api/groups/{gid}/unlock", headers=host)).status_code == 200
    assert (
        await client.post(
            f"/api/groups/{gid}/items",
            headers=host,
            json={"dish_id": "D0001", "quantity": 15},
        )
    ).status_code == 200
    assert (await client.post(f"/api/groups/{gid}/lock", headers=host)).status_code == 200
    hv_preview = (await client.post(f"/api/groups/{gid}/preview", headers=host)).json()
    assert hv_preview["total_paise"] > 200_000
    stage1_a = await client.post(
        f"/api/groups/{gid}/place",
        headers={**host, "Idempotency-Key": "grp-hv-s1"},
        json={"confirmation_id": hv_preview["confirmation_id"], "action": "approve"},
    )
    assert stage1_a.status_code == 200
    assert stage1_a.json()["status"] == "additional_confirmation_required"
    stage1_b = await client.post(
        f"/api/groups/{gid}/place",
        headers={**host, "Idempotency-Key": "grp-hv-s1"},
        json={"confirmation_id": hv_preview["confirmation_id"], "action": "approve"},
    )
    assert stage1_b.status_code == 200
    assert stage1_b.json()["challenge_id"] == stage1_a.json()["challenge_id"]

    # Mismatched body with reused key -> 409 IDEMPOTENCY_CONFLICT.
    conflict = await client.post(
        f"/api/groups/{gid}/place",
        headers={**host, "Idempotency-Key": "grp-hv-s1"},
        json={"confirmation_id": hv_preview["confirmation_id"], "action": "decline"},
    )
    assert conflict.status_code == 409
    assert conflict.json()["error"]["code"] == "IDEMPOTENCY_CONFLICT"

    stage2_a = await client.post(
        f"/api/groups/{gid}/place",
        headers={**host, "Idempotency-Key": "grp-hv-s2"},
        json={
            "confirmation_id": hv_preview["confirmation_id"],
            "action": "approve",
            "challenge_id": stage1_a.json()["challenge_id"],
            "approved_total_paise": stage1_a.json()["total_paise"],
        },
    )
    assert stage2_a.status_code == 200
    assert stage2_a.json()["status"] == "placed"
    stage2_b = await client.post(
        f"/api/groups/{gid}/place",
        headers={**host, "Idempotency-Key": "grp-hv-s2"},
        json={
            "confirmation_id": hv_preview["confirmation_id"],
            "action": "approve",
            "challenge_id": stage1_a.json()["challenge_id"],
            "approved_total_paise": stage1_a.json()["total_paise"],
        },
    )
    assert stage2_b.status_code == 200
    assert stage2_b.json()["order_id"] == stage2_a.json()["order_id"]


async def test_group_schema_bounds_and_non_tightening_diet_noop(client: AsyncClient) -> None:
    host = await _token(client, budget=5000)
    # Oversized allergen element, version overflow, and paise overflow fail with 422.
    assert (
        await client.post(
            "/api/groups", headers=host, json={"title": "Bad", "shared_allergens": ["a" * 65]}
        )
    ).status_code == 422
    created = (
        await client.post("/api/groups", headers=host, json={"title": "Veg", "shared_diet": "veg"})
    ).json()
    gid = created["group_id"]
    version = created["version"]
    assert (
        await client.patch(
            f"/api/groups/{gid}",
            headers=host,
            json={"expected_version": 2_147_483_648},
        )
    ).status_code == 422
    assert (
        await client.post(
            f"/api/groups/{gid}/place",
            headers=host,
            json={
                "confirmation_id": "x" * 24,
                "action": "approve",
                "challenge_id": "y" * 24,
                "approved_total_paise": 10**30,
            },
        )
    ).status_code == 422
    # Sending a weaker diet ("nonveg") or null keeps "veg" without bumping version.
    same = await client.patch(
        f"/api/groups/{gid}",
        headers=host,
        json={"shared_diet": "nonveg"},
    )
    assert same.status_code == 200
    assert same.json()["shared_safety"]["shared_diet"] == "veg"
    assert same.json()["version"] == version
    cleared = await client.patch(
        f"/api/groups/{gid}",
        headers=host,
        json={"shared_diet": None},
    )
    assert cleared.status_code == 200
    assert cleared.json()["shared_safety"]["shared_diet"] == "veg"
    assert cleared.json()["version"] == version
    # Active invites per group are bounded to prevent abuse.
    for _ in range(20):
        assert (
            await client.post(f"/api/groups/{gid}/invites", headers=host, json={})
        ).status_code == 201
    assert (
        await client.post(f"/api/groups/{gid}/invites", headers=host, json={})
    ).status_code == 429
    # Updating a group item still validates policy and rejects wrong owner/version cleanly.
    await client.put(f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"})
    added = (
        await client.post(f"/api/groups/{gid}/items", headers=host, json={"dish_id": "D0001"})
    ).json()
    item_id = added["items"][0]["id"]
    updated = await client.patch(
        f"/api/groups/{gid}/items/{item_id}",
        headers=host,
        json={"quantity": 2, "expected_version": added["version"]},
    )
    assert updated.status_code == 200
    assert updated.json()["items"][0]["quantity"] == 2


async def test_group_order_excluded_from_personal_preferences(
    client: AsyncClient, seeded_engine: AsyncEngine
) -> None:
    from sqlalchemy import text

    host = await _token(client, diet="nonveg", budget=5000)
    gid = (await client.post("/api/groups", headers=host, json={"title": "Team Meal"})).json()[
        "group_id"
    ]
    await client.put(f"/api/groups/{gid}/restaurant", headers=host, json={"restaurant_id": "R001"})
    await client.post(f"/api/groups/{gid}/items", headers=host, json={"dish_id": "D0001"})
    await client.post(f"/api/groups/{gid}/lock", headers=host)
    preview = (await client.post(f"/api/groups/{gid}/preview", headers=host)).json()
    receipt = (
        await client.post(
            f"/api/groups/{gid}/place",
            headers=host,
            json={"confirmation_id": preview["confirmation_id"], "action": "approve"},
        )
    ).json()
    order_id = UUID(receipt["order_id"])
    # Walk the order through the guarded lifecycle trigger to delivered.
    async with seeded_engine.begin() as conn:
        for status in ("accepted", "preparing", "out_for_delivery", "delivered"):
            nxt = "NULL" if status == "delivered" else "next_transition_at + interval '15 seconds'"
            await conn.execute(
                text(
                    f"UPDATE orders SET status = :st, status_changed_at = next_transition_at, "
                    f"next_transition_at = {nxt} WHERE id = :oid"
                ),
                {"st": status, "oid": order_id},
            )
    prefs = (await client.get("/api/preferences", headers=host)).json()
    assert prefs["completed_orders"] == 0
    assert prefs["frequent_dishes"] == []
