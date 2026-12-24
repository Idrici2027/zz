"""Small dependency-free vector and matrix primitives for AGENT Z.

The implementation is deliberately explicit and deterministic. It validates
shapes and finite numeric values instead of delegating the first math milestone
to a framework. Tensor storage and neural-network operations are separate later
milestones.
"""

from __future__ import annotations

from dataclasses import dataclass
import math
from typing import Iterable


class MathError(ValueError):
    """Base error for invalid numeric values or operations."""


class MathShapeError(MathError):
    """Raised when dimensions do not support an operation."""


class MathValueError(MathError):
    """Raised when a vector or matrix contains invalid values."""


def _finite(value: float) -> float:
    number = float(value)
    if not math.isfinite(number):
        raise MathValueError("values must be finite")
    return number


@dataclass(frozen=True)
class Vector:
    values: tuple[float, ...]

    def __post_init__(self) -> None:
        values = tuple(_finite(value) for value in self.values)
        if not values:
            raise MathValueError("vector must not be empty")
        object.__setattr__(self, "values", values)

    @classmethod
    def from_values(cls, values: Iterable[float]) -> Vector:
        return cls(tuple(values))

    @property
    def dimension(self) -> int:
        return len(self.values)

    def add(self, other: Vector) -> Vector:
        self._require_dimension(other)
        return Vector(tuple(left + right for left, right in zip(self.values, other.values)))

    def subtract(self, other: Vector) -> Vector:
        self._require_dimension(other)
        return Vector(tuple(left - right for left, right in zip(self.values, other.values)))

    def scale(self, scalar: float) -> Vector:
        factor = _finite(scalar)
        return Vector(tuple(factor * value for value in self.values))

    def dot(self, other: Vector) -> float:
        self._require_dimension(other)
        return _finite(sum(left * right for left, right in zip(self.values, other.values)))

    def norm_squared(self) -> float:
        return self.dot(self)

    def norm(self) -> float:
        return _finite(math.sqrt(self.norm_squared()))

    def _require_dimension(self, other: Vector) -> None:
        if self.dimension != other.dimension:
            raise MathShapeError(f"vector dimensions differ: {self.dimension} != {other.dimension}")


@dataclass(frozen=True)
class Matrix:
    rows: tuple[tuple[float, ...], ...]

    def __post_init__(self) -> None:
        normalized = tuple(tuple(_finite(value) for value in row) for row in self.rows)
        if not normalized or not normalized[0]:
            raise MathValueError("matrix must not be empty")
        width = len(normalized[0])
        if any(len(row) != width for row in normalized):
            raise MathShapeError("matrix rows must have equal width")
        object.__setattr__(self, "rows", normalized)

    @classmethod
    def from_rows(cls, rows: Iterable[Iterable[float]]) -> Matrix:
        return cls(tuple(tuple(row) for row in rows))

    @property
    def shape(self) -> tuple[int, int]:
        return len(self.rows), len(self.rows[0])

    def add(self, other: Matrix) -> Matrix:
        self._require_shape(other)
        return Matrix.from_rows(
            (left + right for left, right in zip(row_left, row_right))
            for row_left, row_right in zip(self.rows, other.rows)
        )

    def subtract(self, other: Matrix) -> Matrix:
        self._require_shape(other)
        return Matrix.from_rows(
            (left - right for left, right in zip(row_left, row_right))
            for row_left, row_right in zip(self.rows, other.rows)
        )

    def scale(self, scalar: float) -> Matrix:
        factor = _finite(scalar)
        return Matrix.from_rows((factor * value for value in row) for row in self.rows)

    def transpose(self) -> Matrix:
        return Matrix.from_rows(zip(*self.rows))

    def matmul(self, other: Matrix) -> Matrix:
        left_rows, left_columns = self.shape
        right_rows, right_columns = other.shape
        if left_columns != right_rows:
            raise MathShapeError(f"matrix shapes cannot multiply: {self.shape} x {other.shape}")
        result = tuple(
            tuple(
                _finite(
                    sum(
                        self.rows[row][inner] * other.rows[inner][column]
                        for inner in range(left_columns)
                    )
                )
                for column in range(right_columns)
            )
            for row in range(left_rows)
        )
        return Matrix(result)

    def multiply_vector(self, vector: Vector) -> Vector:
        if self.shape[1] != vector.dimension:
            raise MathShapeError(
                f"matrix/vector shapes cannot multiply: {self.shape} x ({vector.dimension},)"
            )
        return Vector(
            tuple(
                _finite(sum(value * component for value, component in zip(row, vector.values)))
                for row in self.rows
            )
        )

    def _require_shape(self, other: Matrix) -> None:
        if self.shape != other.shape:
            raise MathShapeError(f"matrix shapes differ: {self.shape} != {other.shape}")
