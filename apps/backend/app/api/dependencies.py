from typing import Annotated

from fastapi import Depends, Request, Security
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import get_read_session, get_session
from app.services.auth import Principal, authenticate

Session = Annotated[AsyncSession, Depends(get_session)]
ReadSession = Annotated[AsyncSession, Depends(get_read_session)]
bearer = HTTPBearer(auto_error=False)


async def current_user(
    request: Request,
    db: Session,
    _: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> Principal:
    # The shared resolver checks the raw header list, including duplicate credentials.
    return await authenticate(request, db)


async def current_user_read(
    request: Request,
    db: ReadSession,
    _: Annotated[HTTPAuthorizationCredentials | None, Security(bearer)],
) -> Principal:
    # Identical header/token checks on a shared-pool autocommit session (zero BEGIN/ROLLBACK RTT).
    return await authenticate(request, db)


Authenticated = Annotated[Principal, Depends(current_user)]
ReadAuthenticated = Annotated[Principal, Depends(current_user_read)]
protected = [Depends(current_user)]
read_protected = [Depends(current_user_read)]
