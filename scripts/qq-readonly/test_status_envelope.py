import unittest

try:
    import status_envelope as subject
except ModuleNotFoundError:
    subject=None


def varint(value):
    result=bytearray()
    while value>127:result.append((value&127)|128);value>>=7
    result.append(value);return bytes(result)


class StatusEnvelopeTests(unittest.TestCase):
    def setUp(self):self.assertIsNotNone(subject,'status envelope diagnostic absent')

    def test_known_status_only_is_not_a_text_projection(self):
        inner=varint(42211<<3)+varint(123)+varint(42261<<3)+varint(0)
        raw=varint((40600<<3)|2)+varint(len(inner))+inner
        self.assertEqual(subject.classify(raw,123),('known_status_only','same_time','zero_marker'))

    def test_unknown_text_is_not_recursively_recovered(self):
        raw=varint((45101<<3)|2)+varint(6)+b'SECRET'
        self.assertEqual(subject.classify(raw,123)[0],'unrecognized')
        self.assertEqual(subject.shape(raw),[{'tag':45101,'wire':2,'size':6}])
        self.assertNotIn('SECRET',str(subject.shape(raw)))

    def test_malformed_and_oversized_are_distinct(self):
        self.assertEqual(subject.classify(b'\x80',123)[0],'malformed')
        self.assertEqual(subject.classify(bytes(65537),123)[0],'over_limit')


if __name__=='__main__':unittest.main()
