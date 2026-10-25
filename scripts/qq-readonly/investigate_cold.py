"""One owned first-refresh measurement plus metadata-only cause hypotheses."""
import contextlib
import json
import sys
import cold_profile
import null_relations
import online_source as source
import profile_online


def main():
    owned=key=None
    record={'status':'FAILED','cold':None,'relations':None,'history_stats':None}
    if sys.argv[1:]==['--compare']:record['query_trials']=None
    if sys.argv[1:]==['--observe']:record['observation']=None
    if sys.argv[1:]==['--observe']:record['legacy_verification']=None
    if sys.argv[1:]==['--verify']:record['legacy_verification']=None
    if sys.argv[1:]==['--parallel']:record['parallel_trial']=None
    if sys.argv[1:]==['--final']:
        record.update(parallel_trial=None,quote_probe=None,preview_check=None)
    if sys.argv[1:]==['--projection']:
        record.update(quote_probe=None,preview_check=None)
    try:
        with contextlib.redirect_stdout(profile_online._Sink()),contextlib.redirect_stderr(profile_online._Sink()),source.legacy.reader.native_stderr_suppressed():
            try:
                if sys.argv[1:] not in ([],['--compare'],['--observe'],['--verify'],['--parallel'],['--current-only'],['--final'],['--projection']):raise ValueError()
                key=source.legacy.qualification.key_from_stdin(sys.stdin.buffer)
                scope,directory,dll=source.load_config()
                owned=source.OnlineReader(key,scope,directory,dll);key=None
                if sys.argv[1:]==['--current-only']:
                    # Explicit latency experiment: complete current group/time
                    # window, no historical identity/partition dependency.
                    owned.read_historical_nulls=lambda group:None
                record['cold']=cold_profile.run(owned)
                record['history_stats']=getattr(owned,'history_read_stats',None)
                if record['cold']['status']=='OK':
                    if sys.argv[1:] in (['--parallel'],['--final']):
                        import parallel_history
                        try:
                            actual,stats=parallel_history.read(owned,owned.approved_group)
                            expected=owned.historical_nulls
                            comparison={'expected_rows':len(expected),'rows':len(actual),
                                'missing':len(expected.keys()-actual.keys()),'extra':len(actual.keys()-expected.keys()),
                                'conflicts':sum(actual[key]!=expected[key] for key in actual.keys()&expected.keys())}
                            actual.clear()
                            record['parallel_trial']={'status':'OK','error':None,'stats':stats,'comparison':comparison}
                            if any(comparison[k] for k in ('missing','extra','conflicts')):raise ValueError()
                        except parallel_history.Unsupported as error:
                            record['parallel_trial']={'status':'FAILED','error':error.code,'stats':None,'comparison':None}
                            raise
                    if sys.argv[1:]==['--compare']:
                        import historical_query
                        record['query_trials']=historical_query.compare(owned)
                    if sys.argv[1:] not in (['--current-only'],['--projection']):
                        record['relations']=null_relations.run(owned)
                    if sys.argv[1:] in (['--final'],['--projection']):
                        import quote_probe
                        import preview_check
                        record['quote_probe']=quote_probe.run(owned)
                        record['preview_check']=preview_check.run(owned)
                    if sys.argv[1:] in (['--observe'],['--verify']):
                        import historical_query
                        record['legacy_verification']=historical_query.verify_legacy(owned)
                        if any(record['legacy_verification'][key] for key in ('missing','extra','conflicts')):
                            raise ValueError()
                        if sys.argv[1:]==['--observe']:
                            import observe_nulls
                            record['observation']=observe_nulls.run(owned)
                    record['status']='OK'
            finally:
                key=None
                if owned is not None:owned.close()
    except Exception:
        record['status']='FAILED'
    print(json.dumps(record,allow_nan=False))
    return 0 if record['status']=='OK' else 1


if __name__=='__main__':raise SystemExit(main())
