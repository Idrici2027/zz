"""Acceptance tests for tensor shape, storage, and indexing contracts."""

import unittest

from agentz.tensor_core import Tensor, TensorIndexError, TensorShapeError


class TensorCoreTests(unittest.TestCase):
    def test_row_major_storage_and_strides_are_explicit(self):
        tensor = Tensor.from_flat(range(6), (2, 3))
        self.assertEqual(tensor.shape, (2, 3))
        self.assertEqual(tensor.strides, (3, 1))
        self.assertEqual(tensor.get(0, 0), 0.0)
        self.assertEqual(tensor.get(1, 2), 5.0)
        self.assertEqual(tensor.to_flat(), (0.0, 1.0, 2.0, 3.0, 4.0, 5.0))

    def test_set_is_immutable_and_reshape_preserves_storage(self):
        tensor = Tensor.from_flat([1, 2, 3, 4], (2, 2), dtype="float32")
        updated = tensor.set(9, 0, 1)
        self.assertEqual(tensor.get(0, 1), 2.0)
        self.assertEqual(updated.get(0, 1), 9.0)
        reshaped = updated.reshape((4, 1))
        self.assertEqual(reshaped.shape, (4, 1))
        self.assertEqual(reshaped.get(1, 0), 9.0)
        self.assertEqual(reshaped.dtype, "float32")

    def test_zero_sized_shape_is_representable_but_not_indexable(self):
        tensor = Tensor.zeros((0, 3))
        self.assertEqual(tensor.size, 0)
        self.assertEqual(tensor.data, ())
        with self.assertRaises(TensorIndexError):
            tensor.get(0, 0)

    def test_invalid_shapes_sizes_and_indices_are_rejected(self):
        with self.assertRaises(TensorShapeError):
            Tensor.from_flat([1, 2], (3,))
        with self.assertRaises(TensorShapeError):
            Tensor.from_flat([], ())
        with self.assertRaises(TensorShapeError):
            Tensor.from_flat([1], (1,)).reshape((2,))
        tensor = Tensor.zeros((2, 2))
        with self.assertRaises(TensorIndexError):
            tensor.get(2, 0)
        with self.assertRaises(TensorIndexError):
            tensor.get(0)
        with self.assertRaises(TensorIndexError):
            tensor.get(0, 0, 0)

    def test_dtype_contract_is_restricted(self):
        with self.assertRaisesRegex(ValueError, "dtype"):
            Tensor.from_flat([1], (1,), dtype="int8")


if __name__ == "__main__":
    unittest.main()
