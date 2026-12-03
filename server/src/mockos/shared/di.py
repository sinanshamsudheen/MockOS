"""Tiny service registry used by FastAPI dependencies.

``bootstrap.py`` registers concrete services under their class (or Protocol) key;
``api`` layers fetch them with ``Depends(service(Key))``. Tests register fakes.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any, cast

from fastapi import FastAPI, Request

from mockos.shared.errors import ServiceUnavailableError


class ServiceRegistry:
    def __init__(self) -> None:
        self._items: dict[type[Any], object] = {}

    def register[T](self, key: type[T], instance: T) -> None:
        self._items[key] = instance

    def get[T](self, key: type[T]) -> T:
        try:
            return cast("T", self._items[key])
        except KeyError:
            raise ServiceUnavailableError(f"service {key.__name__} not configured") from None

    def maybe[T](self, key: type[T]) -> T | None:
        return cast("T | None", self._items.get(key))


def registry_of(app: FastAPI) -> ServiceRegistry:
    registry = getattr(app.state, "registry", None)
    if registry is None:
        registry = ServiceRegistry()
        app.state.registry = registry
    return cast("ServiceRegistry", registry)


def service[T](key: type[T]) -> Callable[[Request], T]:
    def _dependency(request: Request) -> T:
        return registry_of(request.app).get(key)

    _dependency.__name__ = f"service_{key.__name__}"
    return _dependency
