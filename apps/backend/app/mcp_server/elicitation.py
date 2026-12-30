"""Spec-compliant MCP URL-mode elicitation helpers (-32042 URL_ELICITATION_REQUIRED)."""

from typing import Any
from uuid import uuid4

from fastapi import Request
from mcp import types
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import UrlElicitationRequiredError


def checkout_url_elicitation(checkout_url: str, *, message: str) -> types.ElicitRequestURLParams:
    return types.ElicitRequestURLParams(
        mode="url",
        message=message,
        url=checkout_url,
        elicitationId=str(uuid4()),
    )


def url_elicitation_required_error(
    checkout_url: str, *, message: str
) -> UrlElicitationRequiredError:
    return UrlElicitationRequiredError(
        [checkout_url_elicitation(checkout_url, message=message)],
        message=message,
    )


def client_supports_url_elicitation(server: Server[Any, Request]) -> bool:
    try:
        session = server.request_context.session
        return session.check_client_capability(
            types.ClientCapabilities(
                elicitation=types.ElicitationCapability(url=types.UrlElicitationCapability())
            )
        )
    except (LookupError, AttributeError):
        return False
