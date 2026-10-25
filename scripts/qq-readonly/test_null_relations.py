"""Synthetic relation hypotheses; no text reconstruction or real sources."""
import unittest

try:
    import null_relations as subject
except ModuleNotFoundError:
    subject=None


def row(ident,seq,*,uid=b'uid',author=2,when=1000,body='null'):
    return (ident,seq,uid,'10',7,10,author,when,1,0,0,2,body,None)


class NullRelationsTests(unittest.TestCase):
    def setUp(self):self.assertIsNotNone(subject,'relation diagnostics absent')

    def test_modulo_match_is_separate_hypothesis_not_recovery(self):
        result=subject.compare([row(1,2**32+5)],[row(2,5,body='blob')],{1:77,2:77})
        self.assertEqual(result['exact_sequence_rows'],0)
        self.assertEqual(result['unique_mod32_identity_rows'],1)
        self.assertEqual(result['unique_author_time_rows'],1)
        self.assertEqual(result['unique_random_author_time_rows'],1)
        self.assertNotIn('77',str(result))
        self.assertNotIn('text',result)

    def test_same_time_other_author_is_not_identity_link(self):
        result=subject.compare([row(1,5)],[row(2,6,uid=b'other',author=3,body='blob')],{})
        self.assertEqual(result['same_second_any_author_rows'],1)
        self.assertEqual(result['unique_author_time_rows'],0)
        self.assertEqual(result['unique_mod32_identity_rows'],0)

    def test_ambiguous_candidates_are_not_unique(self):
        result=subject.compare([row(1,5)],[row(2,6,body='blob'),row(3,7,body='blob')],{})
        self.assertEqual(result['ambiguous_author_time_rows'],1)
        self.assertEqual(result['unique_author_time_rows'],0)


if __name__=='__main__':unittest.main()
