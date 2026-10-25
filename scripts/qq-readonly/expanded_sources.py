"""Expanded, bounded in-memory reference diagnostics. No body/value output.

Read only known 40800/type7 references and 40900 cache edges. Opaque bytes are
never recursively guessed. Direct Content is a diagnostic shape, not recovery.
No qualification, original-body replacement, file, CLI or network entry point.
"""
import time
from types import MappingProxyType
import quote_probe as quote
import online_source as source
from cached_body import _valid_expected, _identity_value, _IDENTITY
from message_coverage import MAX_BYTES, MAX_SEGMENTS, _DecodeError, _fields

MAX_TOTAL_BYTES = 16 * 1024 * 1024
MAX_ROWS = 100000
MAX_DEPTH = 4
MAX_NODES = 128
MAX_UNKNOWN_KEYS = 64
_CACHE_COUNTS = ('outer_wrapper_blobs','direct_content_blobs','other_shape_blobs',
    'nodes','identity_matches','identity_missing_nodes','identity_conflict_nodes',
    'unknown_fields','malformed_blobs','limit_blobs','body_present_nodes',
    'reference_metadata_candidates','reference_candidate_missing_group_nodes',
    'reference_candidate_local_id_conflict_nodes','reference_candidate_unknown_blobs',
    'reference_candidate_unknown_overflow_fields')
_COUNTS = ('original_targets','target_not_found','target_identity_conflict','target_not_null',
    'current_null_targets','reference_id_unavailable_targets','host_rows','body_blobs',
    'cache_blobs','body_over_limit','cache_over_limit','payload_bytes_read','metadata_bytes_read',
    'quote_malformed_blobs','quote_elements','quote_reference_missing','quote_reference_no_target',
    'quote_reference_ambiguous','quote_metadata_conflict_hosts','quote_projection_unavailable_hosts',
    'quote_candidate_hosts','quote_sequence_ambiguous_targets','quote_multiple_host_targets',
    'bound_quote_targets','prior_projection_retained_targets','expanded_only_bound_targets',
    'primary_missing_targets','qualification_not_run','completed',
    'cache_reference_candidate_targets','cache_reference_candidates_with_bound_quote',
    'cache_reference_candidates_without_quote','cache_candidate_unknown_keys')
_OUTER = ('zero','null','positive_match','positive_conflict','other')
_KNOWN_CACHE = {40001:0,40002:0,40003:0,40005:0,40006:0,40008:0,40009:0,40010:0,
    40011:0,40012:0,40013:0,40016:0,40020:2,40021:2,40027:0,40030:0,40033:0,
    40041:0,40050:0,40058:0,40093:2,40094:2,40105:0,40600:2,40720:0,40721:0,
    40800:2,40801:2,40802:2,40900:2,41999:2,49082:0}


class _Limit(Exception):
    pass


def _signed(value):
    return value - 2**64 if value >= 2**63 else value


def _cache_counts():
    return {'cache_' + key: 0 for key in _CACHE_COUNTS}


def inspect_cache(blob, expected, references, *, validated_index=False, reference_index=None,
                  candidate_ids=None, unknown_fields=None):
    """Only metadata; no MsgContent/41999/40600 payload decoding or text output.

    A malformed/limited/unknown blob contributes zero strict identity successes
    even if an earlier child matched. Non-recovery known-metadata clues may
    survive unknown fields, but never malformed/duplicate-identity/limit errors.
    Candidate IDs and unknown tag/wire sinks are atomic per complete blob.
    """
    result = _cache_counts()
    if type(blob) is not bytes or not blob or len(blob) > MAX_BYTES:
        result['cache_limit_blobs' if type(blob) is bytes and len(blob)>MAX_BYTES
               else 'cache_malformed_blobs'] = 1
        return result
    index = expected if validated_index else {value['id']: value for value in expected if _valid_expected(value)}
    if reference_index is None:
        reference_index={}
        for ident,anchor in index.items():
            reference=references.get(ident)
            if type(reference) is int:reference_index.setdefault(reference,[]).append(anchor)
    matches = 0
    candidates=missing_groups=local_conflicts=0
    pending_ids=set();pending_unknown={};unknown_overflow=0
    try:
        outer = list(_fields(blob))
        if outer and all(n == 40900 and w == 2 for n,w,_ in outer):
            result['cache_outer_wrapper_blobs'] = 1
            queue = [(value,1) for _,_,value in outer]
        elif any(n in (40001,40003,40006,40020,40050) for n,_,_ in outer):
            result['cache_direct_content_blobs'] = 1
            queue = [(blob,1)]
        else:
            result['cache_other_shape_blobs'] = 1
            return result
        while queue:
            raw, depth = queue.pop()
            if depth > MAX_DEPTH or result['cache_nodes'] >= MAX_NODES:
                raise _Limit()
            result['cache_nodes'] += 1
            identity = {}; seen=set(); reference=None
            for number, wire, value in _fields(raw):
                if number not in _KNOWN_CACHE:
                    result['cache_unknown_fields'] += 1
                    key=(number,wire)
                    if key in pending_unknown or len(pending_unknown)<MAX_UNKNOWN_KEYS:
                        pending_unknown[key]=pending_unknown.get(key,0)+1
                    else:unknown_overflow+=1
                    continue
                if wire != _KNOWN_CACHE[number]:
                    raise _DecodeError()
                if number in seen and number not in (40800,40801,40802,40900):
                    raise _DecodeError()
                seen.add(number)
                if number == 40900:
                    if len(queue) >= MAX_NODES:
                        raise _Limit()
                    queue.append((value,depth+1))
                elif number == 40800:
                    result['cache_body_present_nodes'] += 1
                elif number == 40006:
                    reference = _signed(value)
                else:
                    for key,(tag,_,_) in _IDENTITY.items():
                        if number == tag:
                            identity[key] = _identity_value(key,value)
                            break
            # A non-recovery clue can omit group/local snowflake ID but must
            # physically carry actual40006 + seq/time/UID. Host source scope
            # is validated by diagnose; present routing/author fields may not
            # conflict. Unknown opaque fields do not erase this known clue.
            if reference is not None and {'seq','time','sender_uid'}<=identity.keys():
                possible=[]
                for anchor in reference_index.get(reference,()):
                    required_match=('seq','time','sender_uid')
                    optional_match=('peer','group','author')
                    if (all(identity[k]==anchor[k] for k in required_match) and
                            all(k not in identity or identity[k]==anchor[k] for k in optional_match)):
                        possible.append(anchor)
                if len(possible)==1:
                    candidates+=1
                    pending_ids.add(possible[0]['id'])
                    missing_groups+=int('group' not in identity)
                    local_conflicts+=int('id' in identity and identity['id']!=possible[0]['id'])
            required = {'id','seq','peer','group','author','time','sender_uid'}
            if not required <= identity.keys():
                result['cache_identity_missing_nodes'] += 1
                continue
            anchor = index.get(identity['id'])
            if anchor is not None and all(identity[key] == anchor[key] for key in required):
                expected_reference = references.get(identity['id'])
                if type(expected_reference) is int and reference != expected_reference:
                    result['cache_identity_conflict_nodes'] += 1
                else:
                    matches += 1
            else:
                result['cache_identity_conflict_nodes'] += 1
        if not result['cache_unknown_fields']:
            result['cache_identity_matches'] = matches
        result['cache_reference_metadata_candidates']=candidates
        result['cache_reference_candidate_missing_group_nodes']=missing_groups
        result['cache_reference_candidate_local_id_conflict_nodes']=local_conflicts
        result['cache_reference_candidate_unknown_blobs']=int(candidates>0 and result['cache_unknown_fields']>0)
        # Commit caller-owned metadata sinks only AFTER every node is valid.
        # Multiple valid nodes may mention one target; IDs remain in memory.
        if candidates:
            result['cache_reference_candidate_unknown_overflow_fields']=unknown_overflow
            if candidate_ids is not None:candidate_ids.update(pending_ids)
            if unknown_fields is not None:
                for key,count in sorted(pending_unknown.items()):
                    if key in unknown_fields or len(unknown_fields)<MAX_UNKNOWN_KEYS:
                        unknown_fields[key]=unknown_fields.get(key,0)+count
                    else:result['cache_reference_candidate_unknown_overflow_fields']+=count
        return result
    except _Limit:
        result['cache_limit_blobs'] = 1
    except Exception:
        result['cache_malformed_blobs'] = 1
    result['cache_identity_matches'] = 0
    return result


def _reference_ids(blob):
    """Return known direct type7 pointer metadata only; never descend opaque bytes."""
    output=[]
    outer=list(_fields(blob))
    if len(outer)>MAX_SEGMENTS:raise _DecodeError()
    for number,wire,raw in outer:
        if number != 40800:continue
        if wire != 2:raise _DecodeError()
        fields=list(_fields(raw))
        if quote._single(fields,45002,0) != ('present',7):continue
        state,value=quote._single(fields,47416,0)
        output.append(_signed(value) if state=='present' else None)
    return output


def _outer_label(value, seq):
    if value is None:return 'null'
    if type(value) is int and value==0:return 'zero'
    if type(value) is int and value>0:return 'positive_match' if value==seq else 'positive_conflict'
    return 'other'


def diagnose(db, group, historical, start, end):
    """Caller owns one readonly snapshot. Return a fixed numeric result or fail."""
    if type(historical) is not dict or len(historical)>MAX_ROWS:
        source.fail('SOURCE_MAPPING_UNCONFIRMED')
    columns={str(row[1]) for row in db.execute('PRAGMA table_info(group_msg_table)')}
    required={'40001','40003','40020','40021','40027','40030','40033','40050','40850','40800','40900'}
    if not required<=columns:source.fail('SCHEMA_UNCONFIRMED')
    result=dict.fromkeys((*_COUNTS,*('quote_outer_'+v+'_hosts' for v in _OUTER)),0)
    for slot in range(MAX_UNKNOWN_KEYS):
        for label in ('tag','wire','count'):
            result[f'cache_candidate_unknown_{label}_{slot:02d}']=0
    result.update(_cache_counts());result['original_targets']=len(historical)
    result['qualification_not_run']=1
    budget={'used':0}; current={}
    reference="CASE WHEN typeof([40006])='integer' THEN [40006] END" if '40006' in columns else 'NULL'
    ids=list(historical)
    for offset in range(0,len(ids),400):
        batch=ids[offset:offset+400]
        sql=('SELECT '+quote._META+',typeof([40800]),'+reference+','+quote._UID_SIZE+
             ' FROM group_msg_table WHERE [40021] IN (?,?) AND [40001] IN ('+','.join('?' for _ in batch)+')')
        for row in quote._rows(db,sql,(str(group),int(group),*batch),budget):
            if budget['used']>MAX_TOTAL_BYTES:source.fail('EXPANDED_LIMIT')
            if row[0] in current:source.fail('IDENTITY_AMBIGUOUS')
            current[row[0]]=row
    targets={};partitions={};by_reference={}
    for ident,expected in historical.items():
        row=current.get(ident)
        if row is None:result['target_not_found']+=1;continue
        if not _valid_expected(expected) or not quote._group_ok(row,group) or source._identity(row)!=expected:
            result['target_identity_conflict']+=1;continue
        if row[8]!='null':result['target_not_null']+=1;continue
        result['current_null_targets']+=1;result['primary_missing_targets']+=1
        if type(row[1]) is not int or row[1]<=0:continue
        key=(quote._partition(row[4]),row[4]);partitions[key]=None
        targets[ident]=(row,expected,key)
        if type(row[9]) is not int:
            result['reference_id_unavailable_targets']+=1
        else:by_reference.setdefault((*key,row[9]),[]).append(ident)
    if len(partitions)>32:source.fail('SOURCE_MAPPING_UNCONFIRMED')
    cache_indexes={};cache_references={}
    for ident,(target,expected,key) in targets.items():
        cache_indexes.setdefault(key,{})[ident]=MappingProxyType(dict(expected))
        cache_references.setdefault(key,{})[ident]=target[9]
    cache_indexes={key:MappingProxyType(value) for key,value in cache_indexes.items()}
    cache_references={key:MappingProxyType(value) for key,value in cache_references.items()}
    cache_reference_indexes={}
    for key,index in cache_indexes.items():
        pointers={}
        for ident,expected in index.items():
            reference=cache_references[key][ident]
            if type(reference) is int:pointers.setdefault(reference,[]).append(expected)
        cache_reference_indexes[key]=MappingProxyType({pointer:tuple(values) for pointer,values in pointers.items()})
    candidates={};total=0;seen_hosts=set()
    cache_candidate_ids=set();candidate_unknown={};bound_quote_ids=set()
    if partitions:
        part_sql=' OR '.join('(typeof([40027])=? AND [40027]=?)' for _ in partitions)
        sql=('SELECT [40001],[40021],[40027],[40030],[40850],typeof([40800]),length([40800]),'
            'CASE WHEN typeof([40800])=\'blob\' AND length([40800])<=65536 THEN [40800] END AS expanded_body,'
            'typeof([40900]),length([40900]),CASE WHEN typeof([40900])=\'blob\' AND length([40900])<=65536 THEN [40900] END '
            'FROM group_msg_table WHERE [40021] IN (?,?) AND ('+part_sql+') '
            'AND [40050]>=? AND [40050]<=? AND (typeof([40800])=\'blob\' OR typeof([40900])=\'blob\') LIMIT 100001')
        params=(str(group),int(group),*(v for pair in partitions for v in pair),start,end)
        for host_row in db.execute(sql,params):
            ident,peer,partition,uin,outer,body_type,body_size,body,cache_type,cache_size,cache=host_row
            if result['host_rows']>=MAX_ROWS:source.fail('EXPANDED_LIMIT')
            if ident in seen_hosts:source.fail('IDENTITY_AMBIGUOUS')
            seen_hosts.add(ident)
            key=(quote._partition(partition),partition)
            if str(peer)!=str(group) or uin not in (None,0,'0',str(group),int(group)) or key not in partitions:
                source.fail('GROUP_MAPPING_CONFLICT')
            result['host_rows']+=1
            cost=sum(len(value) for value in (body,cache) if type(value) is bytes)
            total+=cost
            if budget['used']+total>MAX_TOTAL_BYTES:source.fail('EXPANDED_LIMIT')
            result['body_over_limit']+=int(body_type=='blob' and body_size>MAX_BYTES)
            result['cache_over_limit']+=int(cache_type=='blob' and cache_size>MAX_BYTES)
            if type(body) is bytes:
                result['body_blobs']+=1
                try:pointers=_reference_ids(body)
                except _DecodeError:
                    result['quote_malformed_blobs']+=1;pointers=[]
                result['quote_elements']+=len(pointers)
                host_targets=set()
                for pointer in pointers:
                    if pointer is None:result['quote_reference_missing']+=1;continue
                    matches=by_reference.get((*key,pointer),())
                    if not matches:result['quote_reference_no_target']+=1;continue
                    if len(matches)>1:result['quote_reference_ambiguous']+=1;continue
                    host_targets.add(matches[0])
                for target_id in host_targets:
                    target,expected,_=targets[target_id]
                    structure=quote.inspect_blob(body,expected,reference_id=target[9])
                    metadata_ok=structure['complete_reference_metadata_elements']==1
                    if not metadata_ok:result['quote_metadata_conflict_hosts']+=1
                    projection=quote.project_quote(body,expected,target[9])
                    available=projection.reason=='matched_quote_projection'
                    if metadata_ok and not available:result['quote_projection_unavailable_hosts']+=1
                    label=_outer_label(outer,target[1])
                    result['quote_outer_'+label+'_hosts']+=1
                    result['quote_candidate_hosts']+=1
                    candidates.setdefault(target_id,[]).append((ident,label,metadata_ok,available))
                    del projection
            if type(cache) is bytes:
                result['cache_blobs']+=1
                cache_result=inspect_cache(cache,cache_indexes[key],cache_references[key],validated_index=True,
                                           reference_index=cache_reference_indexes[key],
                                           candidate_ids=cache_candidate_ids,unknown_fields=candidate_unknown)
                for name,value in cache_result.items():result[name]+=value
    for target_id,hosts in candidates.items():
        target,_,key=targets[target_id]
        scope='[40021] IN (?,?) AND typeof([40027])=? AND [40027]=? AND typeof([40003])=\'integer\' AND [40003]=?'
        rows=list(db.execute('SELECT [40001] FROM group_msg_table WHERE '+scope+' LIMIT 2',
                            (str(group),int(group),*key,target[1])))
        if len(rows)!=1 or rows[0][0]!=target_id:
            result['quote_sequence_ambiguous_targets']+=1;continue
        if len(hosts)!=1:result['quote_multiple_host_targets']+=1;continue
        _,label,metadata_ok,available=hosts[0]
        if metadata_ok and available:
            result['bound_quote_targets']+=1
            bound_quote_ids.add(target_id)
            result['prior_projection_retained_targets']+=int(label=='positive_match')
            result['expanded_only_bound_targets']+=int(label!='positive_match')
    result['payload_bytes_read']=total;result['metadata_bytes_read']=budget['used']
    result['cache_reference_candidate_targets']=len(cache_candidate_ids)
    result['cache_reference_candidates_with_bound_quote']=len(cache_candidate_ids & bound_quote_ids)
    result['cache_reference_candidates_without_quote']=len(cache_candidate_ids - bound_quote_ids)
    result['cache_candidate_unknown_keys']=len(candidate_unknown)
    for slot,((tag,wire),count) in enumerate(sorted(candidate_unknown.items())):
        result[f'cache_candidate_unknown_tag_{slot:02d}']=tag
        result[f'cache_candidate_unknown_wire_{slot:02d}']=wire
        result[f'cache_candidate_unknown_count_{slot:02d}']=count
    result['completed']=1
    return result


def run(owned):
    """Reuse existing authorization. No initial source/config/key discovery."""
    if owned.approved_group is None or owned.historical_nulls is None:
        source.fail('SOURCE_MAPPING_UNCONFIRMED')
    try:
        with source.legacy.reader.native_stderr_suppressed():
            with owned.connect('group_info.db') as db:
                group=source.legacy.qualification.metadata.resolve_group(db,owned.scope)
                if str(group)!=str(owned.approved_group):source.fail('GROUP_MAPPING_CONFLICT')
            with owned.connect('nt_msg.db') as db:
                deadline=time.monotonic()+60
                db.set_progress_handler(lambda:int(time.monotonic()>=deadline),1000)
                db.execute('BEGIN')
                try:
                    return diagnose(db,group,owned.historical_nulls,
                        owned.scope['end_epoch_seconds']-7*86400,int(time.time()))
                finally:
                    if db.in_transaction:db.execute('ROLLBACK')
                    db.set_progress_handler(None,0)
    except source.OnlineError:
        raise
    except Exception:
        raise source.OnlineError('EXPANDED_READ_FAILED') from None
