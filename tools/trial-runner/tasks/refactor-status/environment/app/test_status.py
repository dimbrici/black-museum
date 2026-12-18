import unittest

from status import http_label


class HttpLabelTests(unittest.TestCase):
    def test_common_codes_have_labels(self):
        self.assertEqual(http_label(200), "OK")
        self.assertEqual(http_label(404), "Not Found")
        self.assertEqual(http_label(500), "Server Error")

    def test_other_codes_fall_back_to_their_class(self):
        self.assertEqual(http_label(150), "Info")
        self.assertEqual(http_label(202), "Success")
        self.assertEqual(http_label(308), "Redirection")
        self.assertEqual(http_label(400), "Client Error")

    def test_unknown_code_raises(self):
        with self.assertRaises(ValueError):
            http_label(700)
