"""
Every request body is an InputModel (gameplan 9.5, ADR 0035 F2 and F6): an unknown field and a
control character are refused only because each body inherits it. The walk over the app's routes
fails on a body, or a model nested in one, that inherits plain BaseModel.
"""

from typing import Any, get_args

from fastapi.routing import APIRoute, iter_route_contexts
from pydantic import BaseModel

from app.main import app
from app.schemas.base import InputModel

ROUTES = [r for r in iter_route_contexts(app.routes) if isinstance(r.original_route, APIRoute)]


def models_in(annotation: Any, seen: set[type]) -> set[type]:
    """Every pydantic model in an annotation: it, in list[...] or X | None, and in its fields."""
    if isinstance(annotation, type) and issubclass(annotation, BaseModel):
        if annotation in seen:
            return set()
        seen.add(annotation)
        for field in annotation.model_fields.values():
            models_in(field.annotation, seen)
        return seen
    for arg in get_args(annotation):
        models_in(arg, seen)
    return seen


def test_every_request_body_is_an_input_model():
    bodies: set[type] = set()
    for route in ROUTES:
        for param in route.dependant.body_params:
            bodies |= models_in(param.field_info.annotation, set())
    assert bodies, "no request bodies found: the walk is broken"
    assert {m.__name__ for m in bodies if not issubclass(m, InputModel)} == set()


def test_the_walk_finds_a_nested_plain_model():
    # No body nests a model today; this keeps the walk honest for the first one that does.
    class Inner(BaseModel):
        x: int

    class Body(InputModel):
        items: list[Inner] | None = None

    assert models_in(Body, set()) == {Body, Inner}
