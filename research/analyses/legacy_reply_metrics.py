"""Transfer explicitly prepared, body-free reply metrics; never discover old runs.

Strict JSON input is an array of rows; strict JSONL is one row per nonblank line.
Example JSONL (synthetic only)::

    {"case_id":"reply-1","condition":"V2","metrics":{"fool_rate":0,"stance":1}}
    {"case_id":"reply-1","condition":"V3","metrics":{"fool_rate":1},"ai_side":"B"}

Rows have exactly case_id, condition, metrics and optional ai_side. Metrics may
omit any BINARY_METRICS key; present values must be integer 0/1, never null/bool/
float. Absent ai_side is seed-derived; an explicit value must be A or B. Duplicate
(case_id, condition), JSON keys, unknown fields and other legacy shapes fail the
whole input. This tool does not extract fields from private/config/raw reports.

Author-only PowerShell command (create the output directory explicitly first)::

    $ErrorActionPreference = 'Stop'
    python -B research/analyses/legacy_reply_metrics.py --experiment EXP-007 --input-format jsonl --input '<prepared-whitelist.jsonl>' --out-dir '<existing-directory>'
    if ($LASTEXITCODE -ne 0) { throw "metric transfer exit $LASTEXITCODE" }

Writes a new exp-007.jsonl (or exp-008/009), with only the four normalized fields.
validate(rows, experiment), load(path, experiment, input_format) and
analyze(rows, experiment) are importable. analyze is memory-only and does not
publish a report, infer timestamps, read sidecars, or combine experiments.
"""
import argparse
from collections import Counter
import json
import os
from pathlib import Path
import re
import stat
import sys
import tempfile


EVAL_ROOT = Path(__file__).resolve().parents[2] / 'scripts' / 'soul-eval'
if str(EVAL_ROOT) not in sys.path:
    sys.path.insert(0, str(EVAL_ROOT))
from measurement import BINARY_METRICS, ai_position, paired_binary


SEED = 20261027
CONDITIONS = {'EXP-007': ('V2', 'V3'), 'EXP-008': ('C12', 'C40', 'C12+R'),
              'EXP-009': ('C12', 'C12+speaker')}
REQUIRED = frozenset(('case_id', 'condition', 'metrics'))
ALLOWED = REQUIRED | {'ai_side'}
CASE_ID = re.compile(r'reply-[1-9][0-9]*\Z')


class MetricsError(ValueError):
    """Fixed public codes only; input values and filesystem errors stay private."""


def _conditions(experiment):
    if type(experiment) is not str or experiment not in CONDITIONS:
        raise MetricsError('INVALID_EXPERIMENT')
    return CONDITIONS[experiment]


def validate(records, experiment):
    """Validate the entire row list, returning fresh normalized dictionaries."""
    names = _conditions(experiment)
    if type(records) is not list:
        raise MetricsError('INVALID_RECORDS')
    output, seen = [], set()
    for record in records:
        if type(record) is not dict or not REQUIRED <= record.keys() or record.keys() - ALLOWED:
            raise MetricsError('INVALID_ROW_FIELDS')
        identifier, name, metrics = record['case_id'], record['condition'], record['metrics']
        if type(identifier) is not str or CASE_ID.fullmatch(identifier) is None:
            raise MetricsError('INVALID_CASE_ID')
        if type(name) is not str or name not in names:
            raise MetricsError('INVALID_CONDITION')
        if type(metrics) is not dict or metrics.keys() - set(BINARY_METRICS):
            raise MetricsError('INVALID_METRIC_FIELDS')
        if any(type(value) is not int or value not in (0, 1) for value in metrics.values()):
            raise MetricsError('INVALID_METRIC_VALUE')
        identity = (identifier, name)
        if identity in seen:
            raise MetricsError('DUPLICATE_CASE_CONDITION')
        seen.add(identity)
        side = record['ai_side'] if 'ai_side' in record else ai_position(identifier, SEED)
        if type(side) is not str or side not in ('A', 'B'):
            raise MetricsError('INVALID_AI_SIDE')
        output.append({'case_id': identifier, 'condition': name, 'metrics': dict(metrics), 'ai_side': side})
    return output


def _safe_path(path):
    try:
        original = Path(path).absolute()
        for node in (original, *original.parents):
            try:
                details = node.lstat()
            except FileNotFoundError:
                continue
            if stat.S_ISLNK(details.st_mode) or getattr(details, 'st_file_attributes', 0) & 0x400:
                raise MetricsError('REPARSE_PATH_FORBIDDEN')
        return original.resolve()
    except MetricsError:
        raise
    except (OSError, ValueError, TypeError, RuntimeError):
        raise MetricsError('INVALID_PATH') from None


def _object(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise MetricsError('DUPLICATE_JSON_KEY')
        result[key] = value
    return result


def _constant(_value):
    raise MetricsError('INVALID_JSON')


def load(path, experiment, input_format='jsonl'):
    """Read one explicit strict file; no schema inference or sidecar discovery."""
    _conditions(experiment)
    if input_format not in ('json', 'jsonl'):
        raise MetricsError('INVALID_INPUT_FORMAT')
    try:
        source = _safe_path(path)
        if not source.is_file():
            raise MetricsError('INPUT_UNAVAILABLE')
        text = source.read_text(encoding='utf-8-sig')
        decode = lambda value: json.loads(value, object_pairs_hook=_object, parse_constant=_constant)
        records = decode(text) if input_format == 'json' else [decode(line) for line in text.splitlines() if line.strip()]
    except MetricsError:
        raise
    except (OSError, ValueError, TypeError, RecursionError):
        raise MetricsError('INVALID_INPUT') from None
    return validate(records, experiment)


def _rate(values):
    return {'n': len(values), 'mean': sum(values) / len(values) if values else None}


def analyze(records, experiment):
    """Read-only statistics on a single experiment's explicit observed rows."""
    rows = validate(records, experiment)
    names = _conditions(experiment)
    cases = sorted({row['case_id'] for row in rows})
    indexed = {(row['case_id'], row['condition']): row for row in rows}
    conditions = {}
    for name in names:
        members = [row for row in rows if row['condition'] == name]
        conditions[name] = {'rows': len(members), 'missing_condition_n': len(cases) - len(members),
            'metrics': {metric: _rate([row['metrics'][metric] for row in members if metric in row['metrics']])
                        for metric in BINARY_METRICS},
            'fool_rate_by_ai_side': {side: _rate([row['metrics']['fool_rate'] for row in members
                if row['ai_side'] == side and 'fool_rate' in row['metrics']]) for side in ('A', 'B')}}
    comparisons = {}
    for alternative in names[1:]:
        metrics = {}
        for metric in BINARY_METRICS:
            paired = [(indexed[(identifier, names[0])], indexed[(identifier, alternative)]) for identifier in cases
                      if all((identifier, name) in indexed and metric in indexed[(identifier, name)]['metrics']
                             for name in (names[0], alternative))]
            pairs = [(left['metrics'][metric], right['metrics'][metric]) for left, right in paired]
            differences = [right - left for left, right in pairs]
            positions = Counter(left['ai_side'] + right['ai_side'] for left, right in paired)
            metrics[metric] = paired_binary(pairs) | {
                'mean': sum(differences) / len(differences) if differences else None,
                'missing_pair_n': len(cases) - len(pairs),
                'ai_side_pairs': {key: positions[key] for key in ('AA', 'AB', 'BA', 'BB')},
                'paired_difference_constant': bool(differences) and len(set(differences)) == 1,
                'supports_directional_conclusion': False}
        comparisons[alternative + '-' + names[0]] = metrics
    return {'cases': len(cases), 'conditions': conditions, 'comparisons': comparisons, 'limitations': [
        'Cases are the union of explicitly present IDs; cases absent from every condition cannot be counted.',
        'Each metric uses only its own complete pairs; missing rows or metrics are not zeros and may be selective.',
        'Paired intervals and exact McNemar do not adjust contact dependence, repeated judges or multiple comparisons.',
        'Constant differences and sparse or degenerate intervals establish neither equivalence nor safety.',
        'AI position groups are descriptive; position imbalance or cross-condition side changes can confound fool_rate.',
        'Fool_rate is a judge outcome, not a measurement of generation benefit or user acceptance.',
        'Absent ai_side uses the fixed historical seed assumption; it does not verify the actual old request position.',
        'No authorized timestamps are present, so no time blocks, temporal adjustment or cross-experiment pooling is inferred.']}


def _publish(records, source, out_dir, experiment):
    try:
        directory = _safe_path(out_dir)
        if not directory.is_dir():
            raise MetricsError('OUTPUT_DIRECTORY_REQUIRED')
        target = _safe_path(directory / (experiment.lower() + '.jsonl'))
        if target.exists():
            if os.path.samefile(source, target):
                raise MetricsError('OUTPUT_ALIAS_FORBIDDEN')
            raise MetricsError('OUTPUT_EXISTS')
        # Validate and serialize everything before publication. A staged file
        # is linked exclusively so a complete target appears without overwrite.
        encoded = ''.join(json.dumps(row, separators=(',', ':')) + '\n' for row in records)
        descriptor, temporary = tempfile.mkstemp(prefix='.legacy-reply-', suffix='.tmp', dir=directory)
        staged = Path(temporary)
        try:
            with os.fdopen(descriptor, 'w', encoding='utf-8', newline='\n') as stream:
                stream.write(encoded)
                stream.flush()
                os.fsync(stream.fileno())
            os.link(staged, target)
        finally:
            staged.unlink(missing_ok=True)
    except MetricsError:
        raise
    except FileExistsError:
        raise MetricsError('OUTPUT_EXISTS') from None
    except (OSError, ValueError, TypeError):
        raise MetricsError('OUTPUT_FAILED') from None


class _Parser(argparse.ArgumentParser):
    def error(self, _message):
        raise MetricsError('INVALID_ARGUMENTS')


def main(argv=None):
    parser = _Parser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument('--experiment', required=True)
    parser.add_argument('--input-format', choices=('json', 'jsonl'), required=True)
    parser.add_argument('--input', required=True)
    parser.add_argument('--out-dir', required=True)
    try:
        args = parser.parse_args(argv)
        records = load(args.input, args.experiment, args.input_format)
        _publish(records, _safe_path(args.input), args.out_dir, args.experiment)
        print('LEGACY_REPLY_METRICS_WRITTEN')
        return 0
    except MetricsError as error:
        print('LEGACY_REPLY_METRICS_FAILED ' + str(error), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
