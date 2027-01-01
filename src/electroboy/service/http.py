"""Typed HTTP responses returned by registered service routes."""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass
from http import HTTPStatus


@dataclass(frozen=True)
class JsonResponse:
    payload: dict[str, object]
    status: HTTPStatus = HTTPStatus.OK


@dataclass(frozen=True)
class HtmlResponse:
    body: str
    status: HTTPStatus = HTTPStatus.OK


@dataclass(frozen=True)
class TextResponse:
    body: str
    status: HTTPStatus = HTTPStatus.OK
    content_type: str = "text/plain; charset=utf-8"


@dataclass(frozen=True)
class BinaryResponse:
    data: bytes
    content_type: str
    filename: str | None = None
    status: HTTPStatus = HTTPStatus.OK


@dataclass(frozen=True)
class StreamResponse:
    stream: Callable[[], None]


ServiceResponse = (
    JsonResponse | HtmlResponse | TextResponse | BinaryResponse | StreamResponse
)


def byte_range(value, size):
    if not value:
        return 0, size - 1
    match = re.fullmatch(r"bytes=(\d*)-(\d*)", value)
    if not match or not any(match.groups()):
        raise ValueError
    first, last = match.groups()
    start = int(first) if first else max(0, size - int(last))
    end = min(int(last), size - 1) if first and last else size - 1
    if start > end:
        raise ValueError
    return start, end
