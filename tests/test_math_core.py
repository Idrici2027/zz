"""Acceptance tests for dependency-free vector and matrix primitives."""

import math
import unittest

from agentz.math_core import MathShapeError, MathValueError, Matrix, Vector


class MathCoreTests(unittest.TestCase):
    def test_vector_operations(self):
        left = Vector.from_values([1, 2, 3])
        right = Vector.from_values([4, 5, 6])
        self.assertEqual(left.add(right).values, (5.0, 7.0, 9.0))
        self.assertEqual(left.subtract(right).values, (-3.0, -3.0, -3.0))
        self.assertEqual(left.scale(2).values, (2.0, 4.0, 6.0))
        self.assertEqual(left.dot(right), 32.0)
        self.assertAlmostEqual(left.norm(), math.sqrt(14))

    def test_vector_shape_mismatch_is_rejected(self):
        with self.assertRaises(MathShapeError):
            Vector.from_values([1, 2]).add(Vector.from_values([1]))
        with self.assertRaises(MathValueError):
            Vector.from_values([])
        with self.assertRaises(MathValueError):
            Vector.from_values([float("nan")])

    def test_matrix_operations_and_shape(self):
        left = Matrix.from_rows([[1, 2], [3, 4]])
        right = Matrix.from_rows([[5, 6], [7, 8]])
        self.assertEqual(left.shape, (2, 2))
        self.assertEqual(left.add(right).rows, ((6.0, 8.0), (10.0, 12.0)))
        self.assertEqual(left.matmul(right).rows, ((19.0, 22.0), (43.0, 50.0)))
        self.assertEqual(left.transpose().rows, ((1.0, 3.0), (2.0, 4.0)))

    def test_matrix_vector_multiplication(self):
        matrix = Matrix.from_rows([[1, 2, 3], [4, 5, 6]])
        vector = Vector.from_values([1, 0, -1])
        self.assertEqual(matrix.multiply_vector(vector).values, (-2.0, -2.0))

    def test_matrix_shapes_and_rows_are_checked(self):
        with self.assertRaises(MathShapeError):
            Matrix.from_rows([[1, 2]]).matmul(Matrix.from_rows([[1, 2]]))
        with self.assertRaises(MathShapeError):
            Matrix.from_rows([[1, 2], [3]])
        with self.assertRaises(MathValueError):
            Matrix.from_rows([])


if __name__ == "__main__":
    unittest.main()
