"""One authenticated online transaction, then a fixed in-memory R4 preview."""
import sys
import online_source as online

sys.dont_write_bytecode = True
qualification = online.legacy.qualification
# The quote decoder owns the canonical metadata types and value checks.
PLAIN_ATTRIBUTES = qualification.quote_decoder.PLAIN_ATTRIBUTES


def primary_text(blob):
    """Only the primary body is eligible; cache and FTS are never consulted."""
    try:
        decoder = qualification.quote_decoder
        if type(blob) is not bytes or not blob or len(blob) > decoder.MAX_BYTES:
            return None
        root = decoder._fields(blob)
        if all(number == 40800 and wire == 2 for number, wire, _ in root):
            segments = [decoder._fields(value) for _, _, value in root]
        elif any(number == 45002 for number, _, _ in root):
            segments = [root]
        else:
            return None
        if not 1 <= len(segments) <= decoder.MAX_SEGMENTS:
            return None
        texts = []
        for segment in segments:
            if not decoder._allowed(segment, decoder.TEXT_FIELDS):
                return None
            if [(wire, value) for number, wire, value in segment if number == 45002] != [(0, 1)]:
                return None
            direct = [(wire, value) for number, wire, value in segment if number == 45101]
            if len(direct) != 1 or direct[0][0] != 2:
                return None
            value = direct[0][1].decode('utf-8', errors='strict')
            if not value:
                return None
            texts.append(value)
        value = ''.join(texts)
        return value if qualification.reader.pure_text(blob) == value else None
    except (ValueError, TypeError, UnicodeError):
        return None


def build_candidates(rows, *, group, self_id, end, recover_quotes=False):
    metadata = qualification.metadata
    if (type(rows) is not list or type(end) is not int or
            metadata.author_identity(self_id) != self_id or
            metadata.decimal(group) is None or type(recover_quotes) is not bool):
        qualification.reject('READ_FAILED')
    projected, records, bodies = [], {}, {}
    try:
        for row in rows:
            if (type(row) not in (tuple, list) or len(row) != 14 or
                    str(row[3]) != str(group) or row[5] not in (None, 0, '0', group, str(group), int(group))):
                qualification.reject('GROUP_MAPPING_CONFLICT')
            item = (row[0], row[1], row[4], row[6], row[7], row[8])
            projected.append(item)
            if row[0] in bodies:
                qualification.reject('READ_FAILED')
            bodies[row[0]] = row
            author = metadata.author_identity(row[6])
            value = primary_text(row[10]) if row[9] == 'blob' and type(row[10]) is bytes and len(row[10]) <= 65536 else None
            if value is not None and author is not None:
                records[str(row[0])] = {'sender_id': 'qqnt-sender:' + author,
                    'sender_scope': 'self' if author == self_id else 'third_party',
                    '_instant': (row[7], False), 'text': value}

        def recover(target, reply, *, diagnostics, direct_previews):
            diagnostics.begin_reference()
            bound = bodies[reply[0]]
            target_row = bodies[target[0]]
            target_uid = target_row[2]
            if type(target_uid) is bytes:
                try:
                    target_uid = target_uid.decode('utf-8', errors='strict')
                except UnicodeError:
                    target_uid = None
            return qualification.recover_bound_body(bound[10], bound[11], bound[9], target, reply,
                diagnostics=diagnostics, direct_previews=direct_previews,
                target_uid=target_uid, target_message_id=target_row[13])

        return qualification.qualify_rows(projected, records, self_id=self_id,
            start=end - 7 * qualification.reader.DAY, end=end,
            recover_quotes=recover_quotes, recover=recover)
    finally:
        projected.clear()
        records.clear()
        bodies.clear()


def prepare(reader, *, recover_quotes=False):
    """Close the owned reader before returning a detached candidate bundle."""
    acquisition = result = None
    try:
        def builder(rows, *, group, self_id, end):
            return build_candidates(rows, group=group, self_id=self_id, end=end,
                                    recover_quotes=recover_quotes)
        acquisition = reader.refresh(candidate_builder=builder)
        try:
            summary = online.safe_summary(acquisition)
            candidate_summary = online.legacy.preview._safe_summary(acquisition['candidate_bundle'])
            if any(candidate_summary[field] != summary[field] for field in ('window_rows', 'owner_rows')):
                qualification.reject('READ_FAILED')
        except (KeyError, TypeError, ValueError):
            qualification.reject('READ_FAILED')
        result = acquisition.pop('candidate_bundle')
        if result is acquisition or type(result) is not dict:
            qualification.reject('READ_FAILED')
        result.update(source_state='online_committed', qualification_state='completed',
                      observed_at=acquisition['observed_at'], acquisition_summary=summary)
        return result
    finally:
        if acquisition is not None and acquisition is not result:
            online.legacy.preview._clear(acquisition)
        reader.close()


def main():
    owned = bundle = key = None
    try:
        parser = online.legacy._Parser(add_help=False)
        parser.add_argument('--config')
        parser.add_argument('--text-slice')
        parser.add_argument('--recover-quoted-text', action='store_true')
        parser.add_argument('--ttl-seconds', required=True, type=int)
        args = parser.parse_args()
        if sys.stdin.isatty() or not 5 <= args.ttl_seconds <= 1200:
            online.fail('INVALID_INVOCATION')
        # Compatibility flags do not select a second source or stale slice.
        key = qualification.key_from_stdin(sys.stdin.buffer)
        scope, directory, dll = online.load_config()
        owned = online.OnlineReader(key, scope, directory, dll)
        key = None
        try:
            bundle = prepare(owned, recover_quotes=args.recover_quoted_text)
        finally:
            owned = None  # prepare owns close even when acquisition fails.
        online.legacy.preview.serve_bundle(bundle, args.ttl_seconds)
        return 0
    except Exception:
        sys.stderr.write('ONLINE_READ_FAILED\n')
        return 1
    finally:
        key = None
        if bundle is not None:
            online.legacy.preview._clear(bundle)
        if owned is not None:
            owned.close()


if __name__ == '__main__':
    raise SystemExit(main())
