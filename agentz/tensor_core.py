"""Dependency-free tensor storage and indexing for AGENT Z.

Tensors use immutable flat row-major storage. Dimension order is explicit:
for shape (d0, d1, ...), the last dimension changes fastest. Zero-sized
shapes are representable but cannot be indexed. Rank-zero scalars are deferred
to a later milestone so the first contract stays unambiguous.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Iterable

from .math_core import _finite


class TensorError(ValueError):
    """Base error for invalid tensor contracts."""


class TensorShapeError(TensorError):
    """Raised for invalid shapes or incompatible reshape operations."""


class TensorIndexError(TensorError, IndexError):
    """Raised when tensor indices are missing, extra, or out of bounds."""


@dataclass(frozen=True)
class Tensor:
    data: tuple[float, ...]
    shape: tuple[int, ...]
    dtype: str = "float64"

    def __post_init__(self) -> None:
        shape = tuple(self.shape)
        if not shape:
            raise TensorShapeError("rank-zero tensors are not supported")
        if any(not isinstance(size, int) or size < 0 for size in shape):
            raise TensorShapeError("shape dimensions must be non-negative integers")
        if self.dtype not in {"float32", "float64"}:
            raise TensorError("dtype must be float32 or float64")
        data = tuple(_finite(value) for value in self.data)
        expected = _product(shape)
        if len(data) != expected:
            raise TensorShapeError(f"data length does not match shape: {len(data)} != {expected}")
        object.__setattr__(self, "shape", shape)
        object.__setattr__(self, "data", data)

    @classmethod
    def from_flat(
        cls,
        values: Iterable[float],
        shape: Iterable[int],
        *,
        dtype: str = "float64",
    ) -> Tensor:
        return cls(tuple(values), tuple(shape), dtype)

    @classmethod
    def zeros(cls, shape: Iterable[int], *, dtype: str = "float64") -> Tensor:
        normalized_shape = tuple(shape)
        return cls((0.0,) * _product(normalized_shape), normalized_shape, dtype)

    @property
    def rank(self) -> int:
        return len(self.shape)

    @property
    def size(self) -> int:
        return len(self.data)

    @property
    def strides(self) -> tuple[int, ...]:
        stride = 1
        result: list[int] = []
        for dimension in reversed(self.shape):
            result.append(stride)
            stride *= dimension
        return tuple(reversed(result))

    def get(self, *indices: int) -> float:
        return self.data[self._flat_index(indices)]

    def set(self, value: float, *indices: int) -> Tensor:
        position = self._flat_index(indices)
        updated = list(self.data)
        updated[position] = _finite(value)
        return Tensor(tuple(updated), self.shape, self.dtype)

    def reshape(self, shape: Iterable[int]) -> Tensor:
        new_shape = tuple(shape)
        if not new_shape:
            raise TensorShapeError("rank-zero tensors are not supported")
        if _product(new_shape) != self.size:
            raise TensorShapeError(
                f"reshape changes size: {self.shape} ({self.size}) -> {new_shape} ({_product(new_shape)})"
            )
        return Tensor(self.data, new_shape, self.dtype)

    def to_flat(self) -> tuple[float, ...]:
        return self.data

    def _flat_index(self, indices: tuple[int, ...]) -> int:
        if len(indices) != self.rank:
            raise TensorIndexError(f"expected {self.rank} indices, got {len(indices)}")
        position = 0
        for index, dimension, stride in zip(indices, self.shape, self.strides):
            if not isinstance(index, int):
                raise TensorIndexError("indices must be integers")
            if index < 0 or index >= dimension:
                raise TensorIndexError(f"index {index} is outside dimension of size {dimension}")
            position += index * stride
        return position


def _product(shape: tuple[int, ...]) -> int:
    if not shape:
        raise TensorShapeError("rank-zero tensors are not supported")
    result = 1
    for dimension in shape:
        if not isinstance(dimension, int) or dimension < 0:
            raise TensorShapeError("shape dimensions must be non-negative integers")
        result *= dimension
    return result
