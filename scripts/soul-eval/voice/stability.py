"""Author-scoped M1 diagnostics. Only the existing production bridge dispatches."""
import argparse
import json
from pathlib import Path
import sys

import metrics
from build_sets import _output_path
from diagnostics import restore_run
from evaluation import PRIMARY_JUDGE, choice
from run import Bridge, Budget, StopRun, credential_source, load_identifiers, write_json

SESSION_LIMIT = 1_500_000
LAB = Path('E:/SoulVoiceLab/20261030')


def select_d1(rows):
    inconsistent = [r for r in rows if not r['swap_consistent']]
    consistent = [r for r in rows if r['swap_consistent']][:10]
    if len(inconsistent) != 10 or len(consistent) != 10:
        raise ValueError('D1_SELECTION_SIZE_CHANGED')
    selected = {r['case_id'] for r in inconsistent + consistent}
    return [r for r in rows if r['case_id'] in selected]


def repeat_metrics(rows):
    if not rows:
        raise ValueError('NO_COMPLETED_REPEATS')
    values = []
    for row in rows:
        first, second = row['original'], row['swapped']
        if any(len(v) != 3 or any(c not in ('A', 'B') for c in v) for v in (first, second)):
            raise ValueError('INVALID_REPEAT_VOTES')
        same = lambda v: sum(v[i] == v[j] for i in range(3) for j in range(i+1,3))/3
        values.append({'same_order':(same(first)+same(second))/2,
            'unanimous_orders':(int(len(set(first))==1)+int(len(set(second))==1))/2,
            'cross_order':sum(a != b for a in first for b in second)/9,
            'majority_cross_order':int((first.count('A')>=2)!=(second.count('A')>=2))})
    return {key:metrics.interval(values,lambda rs,k=key:sum(r[k] for r in rs)/len(rs))
            for key in values[0]}


def session_budget(ledger, maximum=SESSION_LIMIT):
    """Reuse one existing Budget across steps; unsettled/error sessions never resume."""
    ledger=Path(ledger)
    budget=Budget(maximum,ledger)
    if not ledger.exists():
        budget.record({'event':'session','max_tokens':maximum})
        return budget
    events=[json.loads(line) for line in ledger.read_text(encoding='utf-8').splitlines()]
    if not events or events[0] != {'event':'session','max_tokens':maximum}:
        raise ValueError('SESSION_LIMIT_CHANGED')
    pending,seen,used={},set(),0
    for event in events[1:]:
        kind=event.get('event')
        if kind=='stop':raise ValueError('SESSION_ALREADY_STOPPED')
        if kind not in ('dispatch_reserved','result'):raise ValueError('INVALID_SESSION_LEDGER')
        key=(event.get('case_id'),event.get('operation'))
        amount=event.get('tokens')
        if not all(isinstance(x,str) for x in key) or type(amount) is not int or amount<0:
            raise ValueError('INVALID_SESSION_LEDGER')
        if kind=='dispatch_reserved':
            if key in seen or amount<=0 or used+sum(pending.values())+amount>maximum:
                raise ValueError('INVALID_SESSION_LEDGER')
            pending[key]=amount
            seen.add(key)
        else:
            if key not in pending or amount>pending.pop(key):
                raise ValueError('INVALID_SESSION_LEDGER')
            used+=amount
    if pending:raise ValueError('SESSION_HAS_UNSETTLED_REQUEST')
    if used>maximum:raise ValueError('INVALID_SESSION_LEDGER')
    budget.used=used
    return budget


def source_materials(source, rows):
    materials={}
    for row in rows:
        first=json.loads((source/f"{row['first_request_index']:05d}-request.json").read_text(encoding='utf-8'))
        second=json.loads((source/f"{row['second_request_index']:05d}-request.json").read_text(encoding='utf-8'))
        a,b=first['material'],second['material']
        if (first['operation']!='blind' or second['operation']!='blind'
                or set(a)!={'context','A','B'} or b!=(a|{'A':a['B'],'B':a['A']})):
            raise ValueError('SOURCE_SWAP_MISMATCH')
        materials[row['case_id']]=(a,b)
    return materials


def d1(source, bridge, folder):
    if json.loads((source/'calibration.json').read_text(encoding='utf-8')).get('primary_judge')!=PRIMARY_JUDGE:
        raise StopRun('CALIBRATION_MODEL_MISMATCH')
    selected=select_d1(restore_run(source)['rows'])
    materials=source_materials(source,selected)
    path=folder/'D1.json'
    if path.exists():raise ValueError('STAGE_ALREADY_STARTED')
    report={'stage':'D1','planned_new_calls':80,'status':'running','rows':[],'primary_judge':PRIMARY_JUDGE,
            'bootstrap_unit':'whole_case','bootstrap_samples':2000,'bootstrap_seed':20261030,
            'selection':'all 10 inconsistent and first 10 consistent from calibration-02; diagnostic strata, not population estimate',
            'credential_source':credential_source()}
    write_json(path,report)
    start=bridge.budget.used
    for old in selected:
        row={key:old[key] for key in ('case_id','contact_hash','alternate_position')}
        row.update(original_consistent=old['swap_consistent'],
                   original=[old['first_choice']],swapped=[old['second_choice']])
        report['rows'].append(row)
        a,b=materials[row['case_id']]
        for _ in range(2):
            for field,material in (('original',a),('swapped',b)):
                row[field].append(choice(bridge.call(row,'blind',material)))
                write_json(path,report)
    report['metrics']=repeat_metrics(report['rows'])
    report['strata']={name:repeat_metrics([r for r in report['rows'] if r['original_consistent']==value])
                      for name,value in (('previously_consistent',1),('previously_inconsistent',0))}
    report.update(status='completed',new_calls=80,tokens=bridge.budget.used-start,
                  sampling_noise_flag=report['metrics']['same_order']['value']<.8)
    write_json(path,report)
    return report


def main(argv=None):
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--stage',choices=['D1'],required=True)
    parser.add_argument('--session-dir',required=True)
    parser.add_argument('--bridge',required=True)
    parser.add_argument('--endpoint',required=True)
    parser.add_argument('--identifiers',required=True,help='explicit local JSON names/accounts table')
    parser.add_argument('--max-tokens',type=int,required=True)
    args=parser.parse_args(argv)
    folder=Path(args.session_dir).resolve()
    budget=None
    try:
        identifiers=load_identifiers(args.identifiers)
        if folder.parent!=LAB.resolve() or not folder.name.startswith('calibration-03'):
            raise ValueError('DIAGNOSTIC_RUN_LOCATION_REFUSED')
        if args.max_tokens!=SESSION_LIMIT:raise ValueError('DIAGNOSTIC_LIMIT_REFUSED')
        if not folder.exists():_output_path(folder).mkdir()
        budget=session_budget(folder/'ledger.jsonl',args.max_tokens)
        bridge=Bridge(args.bridge,budget,folder,endpoint=args.endpoint,identifiers=identifiers)
        ledger=[json.loads(line) for line in (folder/'ledger.jsonl').read_text(encoding='utf-8').splitlines()]
        bridge.count=sum(e['event']=='dispatch_reserved' for e in ledger)
        report=d1(LAB/'calibration-02',bridge,folder)
        write_json(folder/'completion.json',{'status':'completed','stage':args.stage,'tokens':budget.used,
                   'reserved':budget.reserved,'max_tokens':budget.maximum,'calls':bridge.count,
                   'credential_source':credential_source()})
        print(json.dumps({'stage':args.stage,'new_calls':report['new_calls'],'tokens':report['tokens'],
                          'metrics':report['metrics'],'strata':report['strata']},ensure_ascii=True))
        return 0
    except Exception as error:
        code=str(error) if isinstance(error,StopRun) else 'DIAGNOSTIC_INPUT_OR_RESULT_INVALID'
        if folder.is_dir():write_json(folder/'completion.json',{'status':'stopped','stage':args.stage,'code':code,
             'tokens':budget.used if budget else None,'reserved':budget.reserved if budget else None})
        sys.stderr.write(f'DIAGNOSTIC_STOPPED {code}\n')
        return 2


if __name__=='__main__':raise SystemExit(main())
