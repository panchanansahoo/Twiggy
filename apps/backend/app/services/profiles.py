from datetime import UTC, datetime
from decimal import Decimal
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import delete, func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.preferences import to_paise
from app.core.security import Passwords, unauthorized
from app.models.catalog import Allergen, City, Diet, Restaurant
from app.models.identity import AccountToken, Address, AuthSession, User, UserAllergen, UserProfile
from app.schemas.identity import EvalProfile, Identity, Profile, ProfilePatch, Signup
from app.services.auth import Principal


async def supported_city(db: AsyncSession, name: str) -> City:
    city = await db.scalar(select(City).where(City.name == name))
    if city is None:
        raise HTTPException(422)
    return city


async def diet_id(db: AsyncSession, code: str) -> UUID:
    value = await db.scalar(select(Diet.id).where(Diet.code == code))
    if value is None:
        raise HTTPException(422)
    return value


async def set_allergens(db: AsyncSession, owner: UUID, tags: list[str]) -> None:
    ids = (await db.scalars(select(Allergen.id).where(Allergen.code.in_(tags)))).all()
    if len(ids) != len(tags):
        raise HTTPException(422)
    await db.execute(delete(UserAllergen).where(UserAllergen.user_id == owner))
    db.add_all(UserAllergen(user_id=owner, allergen_id=tag) for tag in ids)


async def flush_identity(db: AsyncSession) -> None:
    try:
        await db.flush()
    except IntegrityError as error:
        await db.rollback()
        if getattr(error.orig, "sqlstate", None) == "23505":
            raise HTTPException(409) from error
        raise


async def create_user(db: AsyncSession, data: EvalProfile, passwords: Passwords) -> User:
    city = await supported_city(db, data.city)
    diet = await diet_id(db, data.diet)
    address_line: str | None
    lat: Decimal | None
    lng: Decimal | None
    if isinstance(data, Signup):
        user = User(
            is_evaluation=False, email=data.email, password_hash=await passwords.hash(data.password)
        )
        name = data.name
        address_line, lat, lng = data.delivery_address, data.lat, data.lng
    else:
        user = User(is_evaluation=True)
        name = "Evaluation user"
        # The city centroid is a reproducible synthetic point, never a real customer address.
        lat, lng = (
            await db.execute(
                select(
                    func.round(func.avg(Restaurant.lat), 7), func.round(func.avg(Restaurant.lng), 7)
                ).where(Restaurant.city_id == city.id)
            )
        ).one()
        if lat is None or lng is None:
            raise HTTPException(503)
        address_line = f"Evaluation location, {city.name}"
    db.add(user)
    await flush_identity(db)
    db.add(
        UserProfile(
            user_id=user.id,
            name=name,
            city_id=city.id,
            diet_id=diet,
            budget_paise=to_paise(data.budget) if data.budget is not None else None,
        )
    )
    await set_allergens(db, user.id, data.allergens)
    if address_line:
        db.add(
            Address(
                user_id=user.id,
                city_id=city.id,
                address_line=address_line,
                lat=lat,
                lng=lng,
                is_default=True,
            )
        )
    await db.flush()
    return user


async def locked_profile(db: AsyncSession, owner: UUID) -> UserProfile:
    row = await db.scalar(select(UserProfile).where(UserProfile.user_id == owner).with_for_update())
    if row is None:
        raise HTTPException(404)
    return row


async def default_address(db: AsyncSession, owner: UUID) -> Address | None:
    return await db.scalar(select(Address).where(Address.user_id == owner, Address.is_default))


async def identity(db: AsyncSession, principal: Principal) -> Identity:
    row = (
        await db.execute(
            select(User.email, UserProfile.name)
            .join(UserProfile)
            .where(User.id == principal.user_id)
        )
    ).one()
    return Identity(
        id=principal.user_id, name=row.name, email=row.email, is_evaluation=principal.is_evaluation
    )


async def profile(db: AsyncSession, principal: Principal) -> Profile:
    user = await identity(db, principal)
    row = (
        await db.execute(
            select(City.name, Diet.code, UserProfile.budget_paise)
            .select_from(UserProfile)
            .join(City)
            .join(Diet)
            .where(UserProfile.user_id == user.id)
        )
    ).one()
    tags = (
        await db.scalars(
            select(Allergen.code)
            .join(UserAllergen)
            .where(UserAllergen.user_id == user.id)
            .order_by(Allergen.code)
        )
    ).all()
    address = await default_address(db, user.id)
    return Profile(
        **user.model_dump(),
        city=row.name,
        diet=row.code,
        allergens=list(tags),
        budget=row.budget_paise // 100 if row.budget_paise is not None else None,
        default_address_id=address.id if address else None,
        delivery_address=address.address_line if address else None,
        lat=address.lat if address else None,
        lng=address.lng if address else None,
    )


async def patch_profile(
    db: AsyncSession, principal: Principal, data: ProfilePatch, passwords: Passwords
) -> Profile:
    fields = data.model_fields_set
    if principal.is_evaluation and fields.intersection(
        {"city", "diet", "budget", "allergens", "email"}
    ):
        raise HTTPException(403)
    owner = principal.user_id
    row = await locked_profile(db, owner)
    if data.email is not None:
        encoded = await db.scalar(select(User.password_hash).where(User.id == owner))
        if data.current_password is None or not await passwords.matches(
            data.current_password, encoded
        ):
            raise unauthorized()
        user = await db.get_one(User, owner)
        if data.email != user.email:
            now = datetime.now(UTC)
            user.email = data.email
            user.email_verified_at = None
            await db.execute(
                update(AccountToken)
                .where(
                    AccountToken.user_id == owner,
                    AccountToken.consumed_at.is_(None),
                )
                .values(consumed_at=now)
            )
            await db.execute(
                update(AuthSession)
                .where(
                    AuthSession.user_id == owner,
                    AuthSession.id != principal.session_id,
                    AuthSession.revoked_at.is_(None),
                )
                .values(revoked_at=now, refresh_digest=None)
            )
            await flush_identity(db)
    if data.name is not None:
        row.name = data.name
    if data.diet is not None:
        row.diet_id = await diet_id(db, data.diet)
    if data.allergens is not None:
        await set_allergens(db, owner, data.allergens)
    if "budget" in fields:
        row.budget_paise = to_paise(data.budget) if data.budget is not None else None
    if data.city is not None:
        row.city_id = (await supported_city(db, data.city)).id
    if fields.intersection({"delivery_address", "city", "lat", "lng"}):
        address = await default_address(db, owner)
        if data.delivery_address:
            if address is None:
                address = Address(user_id=owner, is_default=True)
                db.add(address)
            address.address_line = data.delivery_address
            address.city_id = row.city_id
            address.lat, address.lng = data.lat, data.lng
        elif address is not None and address.city_id != row.city_id:
            if "lat" in fields:
                raise HTTPException(422)
            # Retain the saved address but never relabel it with a different city.
            address.is_default = False
        elif "lat" in fields:
            if address is None:
                raise HTTPException(422)
            address.lat, address.lng = data.lat, data.lng
    row.version += 1
    await db.flush()
    result = await profile(db, principal)
    await db.commit()
    return result
