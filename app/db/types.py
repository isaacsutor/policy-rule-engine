from typing import Any

from sqlalchemy.types import UserDefinedType


class VectorType(UserDefinedType):
    """Fallback pgvector SQLAlchemy type used when pgvector-python is unavailable."""

    cache_ok = True

    def __init__(self, dimensions: int) -> None:
        self.dimensions = dimensions

    def get_col_spec(self, **kw: object) -> str:
        return f"vector({self.dimensions})"


def vector_column_type(dimensions: int) -> Any:
    """Use pgvector-python in deployed environments, with a compile-only fallback."""

    try:
        from pgvector.sqlalchemy import Vector
    except ImportError:
        return VectorType(dimensions)
    return Vector(dimensions)
