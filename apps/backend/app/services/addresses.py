from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.catalog import City
from app.models.identity import Address
from app.schemas.identity import AddressCreate, AddressPatch, AddressView
from app.services.auth import Principal
from app.services.profiles import default_address, locked_profile, supported_city


def view(address: Address, city: str) -> AddressView:
    return AddressView(
        id=address.id,
        city=city,
        address_line=address.address_line,
        lat=address.lat,
        lng=address.lng,
        is_default=address.is_default,
    )


async def owned(db: AsyncSession, owner: UUID, address_id: UUID) -> Address:
    address = await db.scalar(
        select(Address).where(Address.id == address_id, Address.user_id == owner)
    )
    if address is None:
        raise HTTPException(404)
    return address


async def list_addresses(db: AsyncSession, owner: UUID) -> list[AddressView]:
    records = await db.execute(
        select(Address, City.name)
        .join(City)
        .where(Address.user_id == owner)
        .order_by(Address.is_default.desc(), Address.created_at, Address.id)
    )
    return [view(address, name) for address, name in records]


async def save_address(
    db: AsyncSession,
    principal: Principal,
    data: AddressCreate | AddressPatch,
    address_id: UUID | None = None,
) -> AddressView:
    owner = principal.user_id
    profile = await locked_profile(db, owner)
    if isinstance(data, AddressCreate):
        address = Address(user_id=owner)
        primary = data.is_default
        if primary is None:
            primary = await default_address(db, owner) is None
    else:
        if address_id is None:
            raise HTTPException(404)
        address = await owned(db, owner, address_id)
        primary = address.is_default if data.is_default is None else data.is_default

    city = (
        await supported_city(db, data.city)
        if data.city
        else await db.get_one(City, address.city_id)
    )
    if principal.is_evaluation and city.id != profile.city_id:
        raise HTTPException(403)
    if primary:
        if not address.is_default:
            await db.execute(
                update(Address)
                .where(Address.user_id == owner, Address.is_default)
                .values(is_default=False)
            )
        profile.city_id = city.id
    if (
        data.address_line is not None
        or address.city_id != city.id
        or "lat" in data.model_fields_set
    ):
        address.lat, address.lng = data.lat, data.lng
    if data.address_line is not None:
        address.address_line = data.address_line
    address.city_id = city.id
    address.is_default = primary
    db.add(address)
    profile.version += 1
    await db.flush()
    result = view(address, city.name)
    await db.commit()
    return result


async def delete_address(db: AsyncSession, owner: UUID, address_id: UUID) -> None:
    profile = await locked_profile(db, owner)
    address = await owned(db, owner, address_id)
    await db.delete(address)
    profile.version += 1
    try:
        await db.commit()
    except IntegrityError as exc:
        await db.rollback()
        raise HTTPException(409) from exc
