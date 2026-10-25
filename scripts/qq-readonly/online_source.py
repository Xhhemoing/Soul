"""Current, committed QQ rows via a strict read-only SQLCipher VFS.

Only the existing approved account/group is selected. No source copies,
checkpoint, migration, network egress, QQ lifecycle action, or body output.
"""
import argparse
import contextlib
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

sys.dont_write_bytecode = True
import snapshot_source as legacy
from storage_diagnostics import StorageDiagnostic, diagnose_storage, summarize_storage
from cached_body import find_cached_body

ROOT = legacy.reader.ROOT
SOURCE_CONFIG = ROOT / 's1-replay-intake-20261024/online-source-local.json'
SUMMARY_COUNTS = ('window_rows', 'owner_rows', 'direct_text_rows', 'primary_body_missing_rows',
                  'undecoded_blob_rows', 'after_old_snapshot_rows', 'cached_candidate_rows')


class OnlineError(Exception):
    pass


def fail(code):
    raise OnlineError(code)


def safe_summary(bundle):
    try:
        summary = bundle['summary']
        if set(summary) != {'kind', *SUMMARY_COUNTS} or summary['kind'] != 'online_acquisition':
            raise ValueError()
        if any(type(summary[key]) is not int or not 0 <= summary[key] <= 100000 for key in SUMMARY_COUNTS):
            raise ValueError()
        total = summary['window_rows']
        if any(summary[key] > total for key in SUMMARY_COUNTS[1:]):
            raise ValueError()
        if summary['primary_body_missing_rows'] + summary['undecoded_blob_rows'] > total:
            raise ValueError()
        if summary['cached_candidate_rows'] > summary['primary_body_missing_rows']:
            raise ValueError()
        return dict(summary)
    except Exception:
        raise ValueError('PREVIEW_INPUT_INVALID') from None


def _identity(row):
    try:
        uid = row[2].decode('utf-8', errors='strict') if type(row[2]) is bytes else row[2]
        if not isinstance(uid, str) or not uid:
            return None
        result = {'id': row[0], 'seq': row[1], 'peer': str(row[3]), 'group': int(row[5]),
                  'author': int(row[6]), 'time': row[7]}
        result['sender_uid'] = uid
        return result
    except (ValueError, TypeError, UnicodeError):
        return None


def _select_rows(db, group, start, end, *, identities=None, partitions=None):
    columns = legacy.qualification.metadata.columns(db, 'group_msg_table')
    required = {'40001', '40003', '40020', '40021', '40027', '40030', '40033', '40050', '40850', '40800'}
    if not required.issubset(columns):
        fail('SCHEMA_UNCONFIRMED')
    cache = "CASE WHEN typeof([40900])='blob' AND length([40900])<=65536 THEN [40900] ELSE NULL END" if '40900' in columns else 'NULL'
    reference_id = "CASE WHEN typeof([40006])='integer' THEN [40006] END" if '40006' in columns else 'NULL'
    sql = ('SELECT [40001],[40003],CAST([40020] AS BLOB),[40021],[40027],[40030],[40033],[40050],[40850],'
           'typeof([40800]),CASE WHEN length(CAST([40800] AS BLOB))<=65536 THEN CAST([40800] AS BLOB) ELSE NULL END,'
           'length(CAST([40800] AS BLOB)),' + cache + ',' + reference_id + ' FROM group_msg_table WHERE [40021] IN (?,?) ')
    params = [str(group), int(group)]
    if partitions is not None:
        if not partitions or len(partitions) > 32:
            fail('SOURCE_MAPPING_UNCONFIRMED')
        sql += 'AND [40027] IN (' + ','.join('?' for _ in partitions) + ') '
        params.extend(partitions)
    if identities is None:
        sql += 'AND [40050]>=? AND [40050]<=? '
        params.extend((start, end))
    else:
        sql += 'AND [40001] IN (' + ','.join('?' for _ in identities) + ') '
        params.extend(identities)
    sql += 'ORDER BY [40050],[40001] LIMIT 100001'
    rows, total_bytes = [], 0
    for row in db.execute(sql, params):
        if len(rows) >= 100000:
            fail('ROW_LIMIT')
        total_bytes += (row[11] or 0) + len(row[12] or b'')
        if total_bytes > 16 * 1024 * 1024:
            fail('TEXT_LIMIT')
        if str(row[3]) != str(group) or row[5] not in (None, 0, '0', group, str(group), int(group)):
            fail('GROUP_MAPPING_CONFLICT')
        if type(row[7]) is not int or type(row[0]) is not int:
            fail('TIME_SCHEMA_UNCONFIRMED')
        rows.append(row)
    return rows


def _storage(row):
    if row[10] is None and type(row[11]) is int and row[11] > 65536:
        if row[9] in ('blob', 'text'):
            return StorageDiagnostic('blob_over_limit' if row[9] == 'blob' else 'storage_text_over_limit')
    return diagnose_storage(row[9], row[10])


def _cached_candidates(rows):
    targets = {row[0]: row for row in rows if row[9] == 'null'}
    by_sequence = {}
    candidates = {}
    for ident, row in targets.items():
        key = (type(row[4]).__name__, row[4], row[1])
        by_sequence.setdefault(key, []).append(ident)
        if row[12] is not None:
            candidates.setdefault(ident, {})[row[0]] = row[12]
    for host in rows:
        if host[12] is None or not legacy.qualification.metadata.positive(host[8]):
            continue
        matching = by_sequence.get((type(host[4]).__name__, host[4], host[8]), [])
        if len(matching) == 1:
            candidates.setdefault(matching[0], {})[host[0]] = host[12]
    matched = {}
    counts = {'attempted': len(candidates), 'matched_cache_copy': 0, 'unavailable': 0}
    for ident, copies in candidates.items():
        expected = _identity(targets[ident])
        valid = []
        if expected is not None and len(copies) <= 32:
            for value in copies.values():
                candidate = find_cached_body(value, expected)
                if candidate.reason == 'matched_cache_copy':
                    valid.append(candidate)
        # Multiple matching copies remain ambiguous even when their bytes agree.
        if len(valid) == 1:
            matched[ident] = valid[0]
            counts['matched_cache_copy'] += 1
        else:
            counts['unavailable'] += 1
    return matched, counts


def _quote_projections(db, group, combined):
    """Bounded same-transaction quote projection, never primary recovery.

    Only NULL targets referenced by a combined-row host receive indexed
    all-time sequence checks. Counts describe candidates; ambiguous rows are
    a subset of unavailable rows, not an additional denominator.
    """
    import quote_probe
    by_sequence, hosts = {}, {}
    for ident, row in combined.items():
        if row[9] == 'null' and legacy.qualification.metadata.positive(row[1]):
            key = (type(row[4]).__name__, row[4], row[1])
            if type(row[4]) in (int, str):
                by_sequence.setdefault(key, []).append(ident)
    for host in combined.values():
        if legacy.qualification.metadata.positive(host[8]):
            key = (type(host[4]).__name__, host[4], host[8])
            if key in by_sequence:
                hosts.setdefault(key, []).append(host)
    candidates = {ident for key in hosts for ident in by_sequence[key]}
    projections = {ident: quote_probe.QuoteProjection() for ident in candidates}
    counts = {'state': 'available' if candidates else 'not_needed',
              'candidate_rows': len(candidates), 'matched_rows': 0,
              'unavailable_rows': len(candidates), 'ambiguous_rows': 0, 'historical_rows': 0}
    if len(candidates) > 32:
        counts['state'] = 'limited'
        return projections, counts
    if not candidates:
        return projections, counts
    try:
        if '40006' not in legacy.qualification.metadata.columns(db, 'group_msg_table'):
            counts['state'] = 'unavailable'
            return projections, counts
        total_bytes = 0
        for key, related_hosts in hosts.items():
            ids = by_sequence[key]
            if len(ids) != 1 or len(related_hosts) != 1:
                counts['ambiguous_rows'] += len(ids)
                continue
            ident = ids[0]
            target, host = combined[ident], related_hosts[0]
            expected = _identity(target)
            if expected is None or str(target[3]) != str(group) or str(host[3]) != str(group):
                continue
            if host[9] != 'blob' or type(host[10]) is not bytes or len(host[10]) > 65536:
                continue
            kind = 'integer' if type(target[4]) is int else 'text'
            scope = '[40021] IN (?,?) AND typeof([40027])=? AND [40027]=? '
            parameters = (str(group), int(group), kind, target[4])
            matches = list(db.execute('SELECT [40001] FROM group_msg_table WHERE ' + scope
                + 'AND [40003]=? LIMIT 2', (*parameters, target[1])))
            if len(matches) != 1 or matches[0][0] != ident:
                counts['ambiguous_rows'] += 1
                continue
            reference = list(db.execute("SELECT CASE WHEN typeof([40006])='integer' THEN [40006] END "
                'FROM group_msg_table WHERE ' + scope + 'AND [40001]=? LIMIT 2', (*parameters, ident)))
            if len(reference) != 1 or type(reference[0][0]) is not int:
                continue
            projected = quote_probe.project_quote(host[10], expected, reference[0][0])
            if projected.reason != 'matched_quote_projection' or type(projected.text) is not str or not projected.text:
                continue
            total_bytes += len(projected.text.encode('utf-8', errors='strict'))
            if total_bytes > legacy.MAX_PREVIEW_TEXT_BYTES:
                counts.update(state='limited', matched_rows=0, unavailable_rows=len(candidates))
                return {key: quote_probe.QuoteProjection() for key in candidates}, counts
            projections[ident] = projected
            counts['matched_rows'] += 1
            counts['unavailable_rows'] -= 1
    except Exception:
        counts.update(state='unavailable', matched_rows=0, unavailable_rows=len(candidates))
        return {key: quote_probe.QuoteProjection() for key in candidates}, counts
    return projections, counts


def read_window(db, group, self_id, *, end, old_end, historical_nulls=None, partitions=None, fts_db=None,
                candidate_builder=None):
    """One short transaction; every next call starts a new SQLite snapshot."""
    own_transaction = not db.in_transaction
    if own_transaction:
        db.execute('BEGIN')
    try:
        if candidate_builder is not None:
            primary = [row for row in db.execute('PRAGMA table_info("group_msg_table")') if row[5]]
            if len(primary) != 1 or primary[0][1] != '40001' or primary[0][2].upper() != 'INTEGER':
                fail('SCHEMA_UNCONFIRMED')
        current = {}
        if historical_nulls is not None:
            ids = list(historical_nulls)
            for offset in range(0, len(ids), 400):
                current.update((row[0], row) for row in _select_rows(db, group, 0, 0, identities=ids[offset:offset + 400]))
            if partitions is None:
                partitions=tuple({row[4] for row in current.values()
                    if legacy.qualification.metadata.decimal(row[4]) is not None})
                if not partitions or len(partitions)>32:
                    fail('SOURCE_MAPPING_UNCONFIRMED')
        rows = _select_rows(db, group, end - 7 * 86400, end, partitions=partitions)
        summary = {'kind': 'online_acquisition', **dict.fromkeys(SUMMARY_COUNTS, 0)}
        diagnostics = [_storage(row) for row in rows]
        storage = summarize_storage(diagnostics)
        combined = {row[0]: row for row in rows}
        combined.update(current)
        cached, cache_counts = _cached_candidates(combined.values())
        quoted, quote_counts = _quote_projections(db, group, combined)
        fts_results = {}
        fts_source = {'state':'not_requested','counts':None,'original_counts':None,'window_projection_rows':None,
                      'original_total_rows':len(historical_nulls) if historical_nulls is not None else None,
                      'original_eligible_rows':None}
        if fts_db is not None:
            import fts_projection
            targets = {}
            for ident, row in combined.items():
                if row[9] != 'null':
                    continue
                identity = _identity(row)
                targets[ident] = ({'id':ident,'seq':identity['seq'],'peer':identity['peer'],
                    'sender_uid':identity['sender_uid'],'time':identity['time'],'partition':row[4]}
                    if identity is not None else None)
            fts_results, fts_counts = fts_projection.read_fts_projections(fts_db, targets)
            valid_targets=fts_counts['window_rows']-fts_counts['invalid_target_rows']
            fts_state = ('not_needed' if not fts_counts['window_rows'] else 'no_valid_targets' if not valid_targets else
                         'unavailable' if fts_counts.get('schema_unavailable_rows',0) or fts_counts.get('query_failed_rows',0)
                         else 'limited' if fts_counts.get('read_limit_rows',0) else 'available')
            fts_source = {**fts_source,'state':fts_state,'counts':fts_counts,'window_projection_rows':0}
            if historical_nulls is not None:
                original_counts = {'window_rows':0,**{reason+'_rows':0 for reason in fts_projection.REASONS}}
                for ident, expected in historical_nulls.items():
                    row = current.get(ident)
                    if row is not None and row[9]=='null' and expected is not None and _identity(row)==expected:
                        result = fts_results[ident]
                        original_counts['window_rows']+=1
                        original_counts[result.reason+'_rows']+=1
                fts_source['original_counts']=original_counts
                fts_source['original_eligible_rows']=original_counts['window_rows']
        output = []
        for row, diagnostic in zip(rows, diagnostics):
            result = diagnostic.projected_result
            text = result.direct_text if result else None
            status = ('primary_body_missing' if diagnostic.reason == 'storage_null' else
                      'body_over_limit' if diagnostic.reason in ('blob_over_limit','storage_text_over_limit') else
                      result.status if result else 'undecoded')
            summary['window_rows'] += 1
            summary['owner_rows'] += int(str(row[6]) == self_id)
            summary['direct_text_rows'] += int(bool(text))
            summary['primary_body_missing_rows'] += int(diagnostic.reason == 'storage_null')
            summary['undecoded_blob_rows'] += int(diagnostic.reason == 'blob_undecoded')
            summary['after_old_snapshot_rows'] += int(row[7] > old_end)
            candidate = cached.get(row[0])
            cached_text = candidate.direct_text if candidate else None
            summary['cached_candidate_rows'] += int(candidate is not None)
            fts_result=fts_results.get(row[0])
            fts_text=fts_result.text if fts_result is not None and fts_result.reason=='matched_text_projection' else None
            quote_result = quoted.get(row[0])
            if fts_text is not None:
                fts_source['window_projection_rows']+=1
            output.append({'row': len(output) + 1, 'status': status, 'direct_text': text,
                           'cached_text': cached_text, 'storage_reason': diagnostic.reason,
                           'fts_text':fts_text,'fts_reason':fts_result.reason if fts_result else 'not_requested',
                           'quoted_text':quote_result.text if quote_result else None,
                           'quote_reason':quote_result.reason if quote_result else 'not_requested',
                           'has_unknown_fields': result.has_unknown_fields if result else False})
        historical_quote_previews = []
        window_ids = {row[0] for row in rows}
        if historical_nulls is not None:
            for ident, projected in quoted.items():
                if (ident not in window_ids and projected.reason == 'matched_quote_projection'
                        and historical_nulls.get(ident) is not None
                        and _identity(combined[ident]) == historical_nulls[ident]):
                    historical_quote_previews.append({'row':len(historical_quote_previews)+1,
                        'quoted_text':projected.text, 'quote_reason':projected.reason})
        quote_counts['historical_rows'] = len(historical_quote_previews)
        comparison = None
        if historical_nulls is not None:
            comparison = dict.fromkeys(('original_null_rows', 'online_primary_backfilled_rows',
                'online_still_null_rows', 'identity_conflict_rows', 'not_found_rows', 'other_unusable_rows'), 0)
            comparison['original_null_rows'] = len(historical_nulls)
            for ident, expected in historical_nulls.items():
                row = current.get(ident)
                if row is None:
                    reason = 'not_found_rows'
                elif expected is None or _identity(row) != expected:
                    reason = 'identity_conflict_rows'
                elif row[9] == 'null':
                    reason = 'online_still_null_rows'
                elif row[9] == 'blob' and row[10] is not None:
                    reason = 'online_primary_backfilled_rows'
                else:
                    reason = 'other_unusable_rows'
                comparison[reason] += 1
            comparison['matched_cached_candidate_rows'] = sum(
                1 for ident in historical_nulls if ident in cached and ident in current
                and historical_nulls[ident] is not None and _identity(current[ident]) == historical_nulls[ident])
        bundle = {'summary': summary, 'storage_diagnostics': storage,
                  'cache_candidates': cache_counts, 'historical_null_comparison': comparison,
                  'quote_projection':quote_counts, 'historical_quote_previews':historical_quote_previews,
                  'fts_source':fts_source,
                  'source_state': 'online_committed', 'qualification_state': 'not_run',
                  'observed_at': datetime.fromtimestamp(end, timezone.utc).isoformat(),
                  'source_rows_preview': output}
        safe_summary(bundle)
        if candidate_builder is not None:
            bundle['candidate_bundle'] = candidate_builder(rows, group=group, self_id=self_id, end=end)
        return bundle
    finally:
        if own_transaction and db.in_transaction:
            db.execute('ROLLBACK')


def load_config(path=SOURCE_CONFIG):
    path = legacy.reader.inside(Path(path), ROOT)
    with path.open('r', encoding='utf-8-sig') as stream:
        selected = json.load(stream, object_pairs_hook=legacy.qualification.exact_object)
    if set(selected) != {'scope_config', 'source_dir', 'vfs_dll'}:
        fail('INVALID_CONFIG')
    scope_path = legacy.reader.inside(Path(selected['scope_config']), ROOT)
    with scope_path.open('r', encoding='utf-8-sig') as stream:
        scope = json.load(stream, object_pairs_hook=legacy.qualification.exact_object)
    account = scope['self_account_id']
    if not isinstance(account, str) or not account.isdecimal():
        fail('SELF_UNCONFIRMED')
    source = Path(selected['source_dir'])
    # The exact private source is explicitly selected from the previously
    # approved account. Do not enumerate login.db, accounts or another folder.
    if not source.is_absolute() or source.name != 'nt_db' or source.parent.name != 'nt_qq' or source.parent.parent.name != account:
        fail('INVALID_PATH')
    for node in (source, *source.parents):
        if node.is_symlink() or node.is_junction():
            fail('INVALID_PATH')
    dll = Path(selected['vfs_dll'])
    expected_dll = Path('E:/SoulSyntheticLab/qq-online-20261024/native/prod.dll')
    if dll.resolve() != expected_dll.resolve() or not dll.is_file():
        fail('INVALID_PATH')
    return scope, source.resolve(), dll.resolve()


class OnlineReader:
    def __init__(self, key, scope, source_dir, dll):
        self.stage = 'load_extension'
        self.last_error_kind = 'none'
        self._key, self.scope, self.source_dir = key, scope, source_dir
        self.api = legacy.reader.driver()
        self.bootstrap = self.api.connect(':memory:', isolation_level=None)
        try:
            self.bootstrap.enable_load_extension(True)
            self.bootstrap.load_extension(str(dll))
        finally:
            self.bootstrap.enable_load_extension(False)
        self.historical_nulls = None
        self.approved_group = None
        self._last_bundle = None

    @contextlib.contextmanager
    def connect(self, name):
        if name not in ('nt_msg.db', 'group_info.db', 'group_msg_fts.db'):
            fail('INVALID_PATH')
        path = self.source_dir / name
        if path.is_symlink() or path.is_junction() or not path.is_file() or path.stat().st_size >= 0x40000000:
            fail('UNSUPPORTED_LAYOUT')
        connection = None
        try:
            connection = self.api.connect(path.as_uri() + '?mode=ro&readonly_shm=1&vfs=soulqq_offset',
                                          uri=True, isolation_level=None, timeout=0.1)
            legacy.reader.apply_key(connection, self._key)
            connection.execute('PRAGMA query_only=ON')
            connection.execute('PRAGMA mmap_size=0')
            connection.execute('PRAGMA temp_store=MEMORY')
            deadline = time.monotonic() + 20
            connection.set_progress_handler(lambda: int(time.monotonic() >= deadline), 1000)
            connection.execute('SELECT count(*) FROM sqlite_master').fetchone()
            yield connection
        finally:
            if connection is not None:
                connection.close()

    def read_historical_nulls(self, group):
        # Only the original NULL identity metadata is selected. Capability
        # fallback preserves the complete serial predicate, never partial data.
        from archive_history import read
        return read(self,group)

    def refresh(self, *, candidate_builder=None):
        try:
            with legacy.reader.native_stderr_suppressed():
                if self.approved_group is None:
                    self.stage = 'bind_original_group'
                    work = legacy.reader.inside(Path(self.scope['work_dir']), ROOT)
                    with contextlib.closing(legacy.reader.open_readonly(work / 'group_info.db', self._key, self.api)) as original_groups:
                        self.approved_group = legacy.qualification.metadata.resolve_group(original_groups, self.scope)
                self.stage = 'verify_current_group'
                with self.connect('group_info.db') as groups:
                    group = legacy.qualification.metadata.resolve_group(groups, self.scope)
                    if str(group) != str(self.approved_group):
                        fail('GROUP_MAPPING_CONFLICT')
                if self.historical_nulls is None:
                    self.stage = 'read_original_nulls'
                    self.historical_nulls = self.read_historical_nulls(group)
                self.stage = 'read_current_window'
                with self.connect('nt_msg.db') as messages:
                    messages.execute('BEGIN')
                    try:
                        # read_window resolves partitions and reuses the same
                        # point-read rows for comparison within this transaction.
                        with contextlib.ExitStack() as stack:
                            fts_db=None
                            try:
                                fts_db=stack.enter_context(self.connect('group_msg_fts.db'))
                                fts_db.execute('BEGIN')
                            except Exception:
                                fts_db=None
                            try:
                                bundle = read_window(messages, group, self.scope['self_account_id'], end=int(time.time()),
                                    old_end=self.scope['end_epoch_seconds'], historical_nulls=self.historical_nulls,
                                    fts_db=fts_db, candidate_builder=candidate_builder)
                                if fts_db is None:
                                    bundle['fts_source']['state']='unavailable'
                            finally:
                                if fts_db is not None and fts_db.in_transaction:
                                    fts_db.execute('ROLLBACK')
                    finally:
                        if messages.in_transaction:
                            messages.execute('ROLLBACK')
            self.stage = 'ready'
            return bundle
        except OnlineError:
            raise
        except Exception as error:
            message = str(error).lower()
            self.last_error_kind = ('interrupted' if 'interrupted' in message else
                'busy' if 'locked' in message or 'busy' in message else
                'unreadable' if 'not a database' in message or 'malformed' in message else
                'readonly' if 'readonly' in message or 'read-only' in message else
                'other')
            fail('ONLINE_READ_FAILED')

    def close(self):
        self._key = None
        self.historical_nulls = None
        self.bootstrap.close()


SHELL = r'''<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>QQ在线只读获取</title><style nonce="NONCE">body{font:16px/1.7 system-ui;background:#f5f5f2;color:#20252b;margin:0}main{max-width:880px;margin:auto;padding:30px 22px}article,section{background:white;border:1px solid #dce1e5;border-radius:12px;padding:20px;margin:18px 0}pre{white-space:pre-wrap;overflow-wrap:anywhere;font:inherit}button{font:inherit;padding:8px 15px;margin-right:10px}summary{cursor:pointer}</style>
<main id="root"><h1>QQ在线只读获取</h1><p>正在建立本机只读事务…</p></main><script nonce="NONCE">
'use strict';const root=document.getElementById('root');let closed=false,deadline=0,page=0,expanded=false;
function el(tag,text,parent=root){const n=document.createElement(tag);if(text!==undefined)n.textContent=text;parent.append(n);return n;}
function clearPage(){closed=true;root.replaceChildren();el('h1','预览已结束');el('p','本机内容已清除。');}
window.addEventListener('pagehide',clearPage);window.addEventListener('pageshow',e=>{if(e.persisted)clearPage();});
document.addEventListener('visibilitychange',()=>{if(deadline&&Date.now()>=deadline)clearPage();});
async function load(){if(closed)return;let data=null;try{const started=Date.now();const r=await fetch('data',{mode:'same-origin',cache:'no-store',credentials:'omit'});if(!r.ok)throw Error();data=await r.json();if(closed)return;const candidateDeadline=started+data.remaining_ms;deadline=deadline?Math.min(deadline,candidateDeadline):candidateDeadline;if(Date.now()>=deadline)throw Error();setTimeout(clearPage,deadline-Date.now());root.replaceChildren();el('h1','QQ在线只读获取');el('p','来源：当前本机数据库的已提交事务。每次读取完成后5秒再刷新；每次请求建立新的短读事务，不代表云端全部历史。');el('p','仅本机临时预览 · 本次不执行回复资格或模型评分 · 刷新不延长本页期限');const s=data.bundle.summary;const panel=el('section');el('h2','获取结果',panel);el('p','窗口记录 '+s.window_rows+' · 本人 '+s.owner_rows+' · 有直接文字片段 '+s.direct_text_rows+' · 主消息体NULL '+s.primary_body_missing_rows+' · BLOB解码失败 '+s.undecoded_blob_rows,panel);el('p','原快照截止后记录 '+s.after_old_snapshot_rows+' · 同身份缓存候选 '+s.cached_candidate_rows,panel);el('p','本次读取时间：'+data.bundle.observed_at,panel);const old=data.bundle.historical_null_comparison;if(old)el('p','原'+old.original_null_rows+'条NULL：当前主消息体已补入 '+old.online_primary_backfilled_rows+'，仍NULL '+old.online_still_null_rows+'，未找到 '+old.not_found_rows+'，身份不符 '+old.identity_conflict_rows+'，其它不可用 '+old.other_unusable_rows,panel);const fts=data.bundle.fts_source;if(fts){const ftsLabels={available:'已读取普通内容表',unavailable:'来源不可用，未认定为记录缺失',limited:'本次读取受限',not_requested:'未读取',not_needed:'没有需要补读的消息',no_valid_targets:'身份不完整，未查询文本'};el('p','全文检索来源：'+(ftsLabels[fts.state]||'待核实'),panel);if(fts.counts)el('p','窗口内身份匹配的搜索文本投影：'+fts.window_projection_rows,panel);if(fts.original_counts)el('p','原缺失总数 '+fts.original_total_rows+'；当前可比对且仍缺主正文的FTS目标 '+fts.original_eligible_rows+'；已取得搜索文本投影 '+fts.original_counts.matched_text_projection_rows,panel);}const qp=data.bundle.quote_projection;if(qp)el('p','引用缓存文字投影 '+qp.matched_rows+' · 其中已滑出当前窗口 '+qp.historical_rows,panel);const details=el('details',undefined);details.open=expanded;el('summary','展开逐行状态（每页100条）',details);const rows=data.bundle.source_rows_preview;const controls=el('div',undefined,details),list=el('div',undefined,details);const prev=el('button','上一页',controls),next=el('button','下一页',controls);page=Math.min(page,Math.max(0,Math.ceil(rows.length/100)-1));function draw(){if(closed)return;list.replaceChildren();prev.disabled=page===0;next.disabled=(page+1)*100>=rows.length;for(const row of rows.slice(page*100,(page+1)*100)){const box=el('article',undefined,list);el('h3','第'+row.row+'行 · '+row.status,box);el('p','来源状态：'+row.storage_reason,box);if(row.has_unknown_fields)el('p','含未解释字段；片段不代表完整消息。',box);el('pre',row.direct_text===null?'无可展示的本条直接文字':row.direct_text,box);if(row.cached_text!==null){el('strong','同身份缓存副本候选，独立来源，不计完整恢复或回复资格',box);el('pre',row.cached_text,box);}if(typeof row.quoted_text==='string'){el('strong','引用缓存文字投影；主正文仍缺失，不代表完整原文或资格',box);el('pre',row.quoted_text,box);}if(typeof row.fts_text==='string'){el('strong','全文检索拍平文本投影；可能滞后或缺格式，不代表完整消息体，也不计回复资格',box);el('pre',row.fts_text,box);}}}prev.addEventListener('click',()=>{if(!closed&&page>0){page--;draw();}});next.addEventListener('click',()=>{if(!closed&&(page+1)*100<rows.length){page++;draw();}});details.addEventListener('toggle',()=>{expanded=details.open;if(details.open)draw();});if(expanded)draw();const prior=data.bundle.historical_quote_previews||[];if(prior.length){const history=el('section');el('h2','已滑出当前窗口的引用投影',history);for(const row of prior){const item=el('article',undefined,history);el('h3','第'+row.row+'条',item);el('strong','引用缓存文字投影；主正文仍缺失，不代表完整原文或资格',item);el('pre',row.quoted_text,item);}}const close=el('button','结束并清除');close.addEventListener('click',()=>{clearPage();fetch('close',{method:'POST',mode:'same-origin',cache:'no-store',credentials:'omit'}).catch(()=>{});});setTimeout(load,5000);}catch{clearPage();}finally{data=null;}}
load();</script></html>'''.replace('每次请求建立新的短读事务', '后续刷新请求建立新的短读事务')


def main():
    owned = None
    bundle = None
    try:
        parser = legacy._Parser(add_help=False)
        parser.add_argument('--config')
        parser.add_argument('--text-slice')
        parser.add_argument('--recover-quoted-text', action='store_true')
        parser.add_argument('--ttl-seconds', required=True, type=int)
        args = parser.parse_args()
        if sys.stdin.isatty() or not 5 <= args.ttl_seconds <= 1200:
            fail('INVALID_INVOCATION')
        key = legacy.qualification.key_from_stdin(sys.stdin.buffer)
        scope, directory, dll = load_config()
        owned = OnlineReader(key, scope, directory, dll)
        key = None
        bundle = owned.refresh()
        legacy.preview.SHELL = SHELL
        legacy.preview.serve_bundle(bundle, args.ttl_seconds, refresh=owned.refresh,
                                    summary_validator=safe_summary, use_initial_bundle=True)
        return 0
    except Exception:
        sys.stderr.write('ONLINE_READ_FAILED\n')
        return 1
    finally:
        if bundle is not None:
            legacy.preview._clear(bundle)
        if owned is not None:
            owned.close()


if __name__ == '__main__':
    raise SystemExit(main())
