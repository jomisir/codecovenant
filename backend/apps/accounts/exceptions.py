"""
Uniform error envelope.

Copy rule from the design brief: errors state what happened and what to do.
They do not apologise. The frontend renders `detail` verbatim, so the message
written here is the message a user reads.
"""

from __future__ import annotations

import logging

from django.core.exceptions import PermissionDenied as DjangoPermissionDenied
from django.http import Http404
from rest_framework import exceptions
from rest_framework.response import Response
from rest_framework.views import exception_handler as drf_exception_handler

logger = logging.getLogger("jebena.security")


def jebena_exception_handler(exc, context):
    if isinstance(exc, Http404):
        exc = exceptions.NotFound("That record does not exist, or is not visible to you.")
    elif isinstance(exc, DjangoPermissionDenied):
        exc = exceptions.PermissionDenied("Your role does not permit this action.")

    response = drf_exception_handler(exc, context)
    if response is None:
        return None

    detail = response.data
    code = getattr(exc, "default_code", "error")
    field_errors: dict | None = None

    if isinstance(detail, dict) and "detail" in detail:
        message = str(detail["detail"])
    elif isinstance(detail, dict):
        field_errors = detail
        message = "Some fields need attention."
    elif isinstance(detail, list):
        message = "; ".join(str(item) for item in detail)
    else:
        message = str(detail)

    payload = {"error": {"code": code, "detail": message}}
    if field_errors:
        payload["error"]["fields"] = field_errors

    if response.status_code in (401, 403):
        request = context.get("request")
        logger.info(
            "denied status=%s path=%s user=%s ip=%s",
            response.status_code,
            getattr(request, "path", "?"),
            getattr(getattr(request, "user", None), "email", "anonymous"),
            getattr(request, "client_ip", None),
        )

    response.data = payload
    return response
