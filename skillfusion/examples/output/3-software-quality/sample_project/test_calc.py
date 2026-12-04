import unittest

from calc import is_missing, safe_div


class CalcTests(unittest.TestCase):
    def test_div(self):
        self.assertEqual(safe_div(6, 3), 2)

    def test_div_by_zero(self):
        self.assertIsNone(safe_div(1, 0))

    def test_missing(self):
        self.assertTrue(is_missing(None))
        self.assertFalse(is_missing(0))


if __name__ == "__main__":
    unittest.main()
