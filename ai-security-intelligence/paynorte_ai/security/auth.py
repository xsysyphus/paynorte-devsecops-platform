"""Autenticação por token e autorização por papel."""

import hashlib
import hmac
from collections.abc import Callable
from typing import Annotated

from fastapi import Depends, HTTPException, Request, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from paynorte_ai.config import Principal, Role, Settings

_bearer = HTTPBearer(auto_error=False, description="Token do cliente")
_MAX_TOKEN = 256


def authenticate(
    request: Request, credentials: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)]
) -> Principal:
    settings: Settings = request.app.state.settings
    if credentials is not None and len(credentials.credentials) <= _MAX_TOKEN:
        digest = hashlib.sha256(credentials.credentials.encode()).hexdigest()
        # percorre todos os clientes: o tempo de resposta não revela qual hash chegou perto
        matches = [item for known, item in settings.principals_by_hash.items() if hmac.compare_digest(known, digest)]
        if matches:
            return matches[0]
    raise HTTPException(status.HTTP_401_UNAUTHORIZED, "autenticação necessária", {"WWW-Authenticate": "Bearer"})


def require(*roles: Role) -> Callable[[Principal], Principal]:
    def check(principal: Annotated[Principal, Depends(authenticate)]) -> Principal:
        if principal.role not in roles:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "papel sem permissão para esta operação")
        return principal

    return check
