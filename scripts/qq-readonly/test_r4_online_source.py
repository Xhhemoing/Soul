"""Synthetic R4 rows only; no QQ database, keys or network."""
import unittest
import io
import contextlib
from unittest.mock import patch
import online_source as online
from test_snapshot_source import blob, field


class R4OnlineTests(unittest.TestCase):
    def test_canonical_plain_text_attributes_do_not_become_text(self):
        import r4_online_source as subject
        attrs = (field(40010, 0) + field(40020, b'uid') +
                 b''.join(field(n, 0) for n in (45103, 45104, 45106, 45108, 45109, 45111)) +
                 field(45105, b'label') + field(45110, b'') + field(49154, b'ver') + field(49155, 1))
        content = field(45002, 1) + field(45101, '直接正文'.encode('utf-8'))
        self.assertEqual(subject.primary_text(field(40800, content + attrs)), '直接正文')
        bad = [field(40010, b'bad-wire'), field(40020, b'\xff'), field(45105, b'\xff'),
               field(49154, b'\xff'), field(45110, field(45101, b'cached')),
               field(45107, 0), field(40010, 0) + field(40010, 0)]
        for index, value in enumerate(bad):
            with self.subTest(index=index):
                self.assertIsNone(subject.primary_text(field(40800, content + value)))

    @staticmethod
    def row(ident, author, timestamp, body, quote=0, partition=7, uid=b'uid', message_id=None):
        return (ident, ident, uid, '10', partition, 10, author, timestamp, quote,
                'null' if body is None else 'blob', body, None if body is None else len(body), None, message_id)

    def test_metadata_recovery_binds_target_uid_and_actual_message_id_column(self):
        import r4_online_source as subject
        snapshot = field(45101, b'TARGET_CACHE_SENTINEL')
        quoted = field(40800, field(45002, 7) + field(47402, 1) + field(47404, 1000) +
                       field(40020, b'target-uid') + field(47416, 2**64-7) + field(47418, 1) +
                       field(47423, snapshot) + field(47423, snapshot))
        quoted += field(40800, field(45002, 1) + field(45101, '本人直接回复'.encode()) + field(45103, 0))
        target = self.row(1, '2', 1000, blob(1, '目标问题'), uid=b'target-uid', message_id=-7)
        reply = self.row(2, '1', 1010, quoted, 1, uid=b'host-uid', message_id=99)
        result = subject.build_candidates([target, reply], group='10', self_id='1', end=605000,
                                          recover_quotes=True)
        self.assertEqual(result['recovery']['recovered'], 1)
        self.assertEqual(result['summary']['qualified_candidates'], 1)
        self.assertEqual(result['candidates'][0]['reference']['text'], '本人直接回复')
        self.assertNotIn('TARGET_CACHE_SENTINEL', str(result))
        self.assertEqual(result['recovery_diagnostics']['reason_counts']['quote_duplicate_field'], 0)
        for uid, message_id in [(b'other', -7), (None, -7), (b'\xff', -7),
                                (b'target-uid', None), (b'target-uid', 1),
                                (b'target-uid', '-7'), (b'target-uid', True)]:
            with self.subTest(uid=uid, message_id=message_id):
                bad_target = self.row(1, '2', 1000, blob(1, '目标问题'), uid=uid, message_id=message_id)
                rejected = subject.build_candidates([bad_target, reply], group='10', self_id='1',
                    end=605000, recover_quotes=True)
                self.assertEqual(rejected['recovery']['outcome_counts']['binding_unconfirmed'], 1)
                self.assertEqual(rejected['summary']['qualified_candidates'], 0)
                self.assertIsNone(rejected['candidates'][0]['reference']['text'])

    def test_pure_primary_rejects_mixed_unknown_duplicate_wire_and_media(self):
        import r4_online_source as subject
        plain = blob(1, '纯文字')
        self.assertEqual(subject.primary_text(plain), '纯文字')
        self.assertEqual(subject.primary_text(plain + blob(1, '二段')), '纯文字二段')
        bad = [plain + blob(2), plain + field(1, 0),
               field(40800, field(45002, 1) + field(45101, b'x') + field(45101, b'y')),
               field(40800, field(45002, 1) + field(45101, b'x') + field(45003, 1)),
               field(40800, field(45002, 1) + field(45101, b'x') + field(45107, 0)),
               field(40800, field(45002, b'1') + field(45101, b'x')),
               field(40800, field(45002, 1) + field(45101, b'\xff')),
               b'x' * 65537, plain * 33]
        for value in bad:
            with self.subTest(kind=bad.index(value)):
                self.assertIsNone(subject.primary_text(value))

    def test_quote_recovery_and_unverified_preview_never_backfill_context(self):
        import r4_online_source as subject
        def reply(seq, timestamp, text, extension=b''):
            return field(40800, field(45002, 7) + field(47402, seq) + field(47404, timestamp) +
                         field(47710, blob(1, 'CACHE_SENTINEL')) + extension) + blob(1, text)
        rows = [self.row(1, '2', 1000, blob(1, '问题一')),
                self.row(2, '1', 1010, reply(1, 1000, '确认答复'), 1),
                self.row(3, '2', 1020, blob(1, '问题二')),
                self.row(4, '1', 1030, reply(3, 1020, '直接字段', field(47423, b'opaque')), 3)]
        result = subject.build_candidates(rows, group='10', self_id='1', end=605000, recover_quotes=True)
        first, second = result['candidates']
        self.assertEqual(first['reference']['text'], '确认答复')
        self.assertTrue(first['eligible'])
        self.assertIsNone(second['reference']['text'])
        self.assertFalse(second['eligible'])
        self.assertEqual(second['direct_text_preview']['text'], '直接字段')
        self.assertIsNone(second['context'][1]['text'])
        self.assertNotIn('CACHE_SENTINEL', str(result))
        self.assertEqual(result['recovery']['recovered'], 1)
        self.assertEqual(result['direct_text_preview_summary']['available'], 1)
        self.assertEqual(len(rows), 4)
        default = subject.build_candidates(rows, group='10', self_id='1', end=605000)
        self.assertNotIn('recovery', default)
        self.assertIsNone(default['candidates'][0]['reference']['text'])

    def test_bad_scope_order_ids_and_partition_types(self):
        import r4_online_source as subject
        rows = [self.row(1, '2', 1000, blob(1, '问题')), self.row(2, '1', 1010, blob(1, '答复'), 1)]
        for variant in (rows[::-1], [rows[0], rows[0]], [rows[0][:-1]],
                        [tuple('99' if i == 3 else value for i, value in enumerate(rows[0]))]):
            with self.assertRaises(subject.qualification.QualificationError):
                subject.build_candidates(variant, group='10', self_id='1', end=605000)
        typed = [rows[0], self.row(2, '1', 1010, blob(1, '答复'), 1, partition='7')]
        self.assertEqual(subject.build_candidates(typed, group='10', self_id='1', end=605000)['summary']['structure_candidates'], 0)

    def test_prepare_closes_on_acquisition_failure(self):
        import r4_online_source as subject
        class Reader:
            closed = False
            def refresh(self, **kwargs): raise RuntimeError('synthetic')
            def close(self): self.closed = True
        reader = Reader()
        with self.assertRaises(RuntimeError): subject.prepare(reader)
        self.assertTrue(reader.closed)

    def test_prepare_rejects_mismatched_window_and_owner_counts(self):
        import r4_online_source as subject
        for window, owner in ((3, 1), (2, 0)):
            class Reader:
                closed = False
                def refresh(self, *, candidate_builder):
                    rows = [R4OnlineTests.row(1, '2', 1000, blob(1, '问题')),
                            R4OnlineTests.row(2, '1', 1010, blob(1, '答复'), 1)]
                    return {'summary': {'kind': 'online_acquisition',
                            **dict.fromkeys(online.SUMMARY_COUNTS, 0),
                            'window_rows': window, 'owner_rows': owner},
                            'observed_at': '1970-01-08T00:03:20+00:00',
                            'candidate_bundle': candidate_builder(rows, group='10', self_id='1', end=605000)}
                def close(self): self.closed = True
            owned = Reader()
            with self.subTest(window=window, owner=owner):
                with self.assertRaisesRegex(subject.qualification.QualificationError, '^READ_FAILED$'):
                    subject.prepare(owned)
                self.assertTrue(owned.closed)

    def test_fifty_limit_and_future_reference_isolation(self):
        import r4_online_source as subject
        rows = []
        for index in range(51):
            rows.append(self.row(index * 2 + 1, '2', 1000 + index * 30, blob(1, '问题')))
            rows.append(self.row(index * 2 + 2, '1', 1010 + index * 30, blob(1, '答复'), index * 2 + 1))
        with self.assertRaisesRegex(subject.qualification.QualificationError, '^CANDIDATE_LIMIT$'):
            subject.build_candidates(rows, group='10', self_id='1', end=605000)
        result = subject.build_candidates(rows[:100], group='10', self_id='1', end=605000)
        self.assertEqual(result['summary']['structure_candidates'], 50)
        self.assertEqual(result['candidates'][-1]['case_id'], 'Q50')
        material = str(result['candidates'][0]['context']) + str(result['candidates'][0]['target'])
        self.assertNotIn('答复', material)

    def test_main_read_failure_has_fixed_error_and_closes(self):
        import r4_online_source as subject
        class Input(io.BytesIO):
            @property
            def buffer(self): return self
            def isatty(self): return False
        class Reader:
            closed = False
            def refresh(self, **kwargs): raise RuntimeError('SECRET_SENTINEL')
            def close(self): self.closed = True
        owned, output = Reader(), io.StringIO()
        with patch.object(subject.sys, 'argv', ['r4', '--ttl-seconds', '5']), \
             patch.object(subject.sys, 'stdin', Input()), \
             patch.object(subject.qualification, 'key_from_stdin', return_value='synthetic'), \
             patch.object(subject.online, 'load_config', return_value=({}, None, None)), \
             patch.object(subject.online, 'OnlineReader', return_value=owned), \
             contextlib.redirect_stderr(output):
            self.assertEqual(subject.main(), 1)
        self.assertTrue(owned.closed)
        self.assertEqual(output.getvalue(), 'ONLINE_READ_FAILED\n')

    def test_main_closes_and_discards_before_serve_without_refresh(self):
        import r4_online_source as subject
        class Input(io.BytesIO):
            @property
            def buffer(self): return self
            def isatty(self): return False
        class Reader:
            closed = False
            def __init__(self, *args): pass
            def refresh(self, *, candidate_builder):
                return {'summary': {'kind': 'online_acquisition', **dict.fromkeys(online.SUMMARY_COUNTS, 0),
                                    'window_rows': 0, 'owner_rows': 0},
                        'observed_at': '1970-01-08T00:00:00+00:00',
                        'candidate_bundle': candidate_builder([], group='10', self_id='1', end=605000)}
            def close(self): self.closed = True
        reader = Reader()
        calls = []
        def serve(bundle, ttl):
            self.assertTrue(reader.closed)
            self.assertEqual(ttl, 5)
            calls.append(bundle['qualification_state'])
        with patch.object(subject.sys, 'argv', ['r4', '--config', 'compat', '--text-slice', 'ignored', '--ttl-seconds', '5']), \
             patch.object(subject.sys, 'stdin', Input()), \
             patch.object(subject.qualification, 'key_from_stdin', return_value='synthetic'), \
             patch.object(subject.online, 'load_config', return_value=({}, None, None)), \
             patch.object(subject.online, 'OnlineReader', return_value=reader), \
             patch.object(subject.online.legacy.preview, 'serve_bundle', side_effect=serve):
            self.assertEqual(subject.main(), 0)
        self.assertEqual(calls, ['completed'])

    def test_recursive_cache_is_not_primary_qualification_text(self):
        import r4_online_source as subject
        cached = field(40800, field(45002, 1) + field(47710, field(45101, b'CACHE_SENTINEL')))
        self.assertEqual(subject.qualification.reader.pure_text(cached), 'CACHE_SENTINEL')
        self.assertIsNone(subject.primary_text(cached))

    def test_prepare_uses_one_callback_and_closes_before_return(self):
        import r4_online_source as subject
        rows = [(1, 1, b'peer', '10', 7, 10, '2', 1000, 0, 'blob', blob(1, '合成问题'), 20, None, None),
                (2, 2, b'owner', '10', 7, 10, '1', 1010, 1, 'blob', blob(1, '合成回复'), 20, None, None)]
        class Reader:
            closed = False
            calls = 0
            def refresh(self, *, candidate_builder):
                self.calls += 1
                result = candidate_builder(rows, group='10', self_id='1', end=605000)
                return {'summary': {'kind': 'online_acquisition', **dict.fromkeys(online.SUMMARY_COUNTS, 0),
                                    'window_rows': 2, 'owner_rows': 1},
                        'observed_at': '1970-01-08T00:03:20+00:00', 'candidate_bundle': result,
                        'source_rows_preview': [{'direct_text': 'not retained'}]}
            def close(self): self.closed = True
        owned = Reader()
        result = subject.prepare(owned)
        self.assertTrue(owned.closed)
        self.assertEqual(owned.calls, 1)
        self.assertEqual(result['summary']['qualified_candidates'], 1)
        self.assertEqual(result['source_state'], 'online_committed')
        self.assertNotIn('source_rows_preview', result)
        self.assertEqual(len(rows), 2)


if __name__ == '__main__':
    unittest.main()
