"""Scoped historical-snapshot preview using the existing local intake policy.

No online DB copying, exporting, model call, or QQ lifecycle operation. The
private legacy adapter supplies scope and strict qualification; this module
adds a non-dropping, explicitly partial view of source elements in memory.
"""
import argparse
import contextlib
import importlib.util
import json
from pathlib import Path
import sys
import tempfile

sys.dont_write_bytecode = True
from message_coverage import decode_message, summarize_coverage

LOCAL_TOOLS = Path('E:/SoulFeedback/tools/s1-replay-intake')
MAX_PREVIEW_TEXT_BYTES = 16 * 1024 * 1024


def _load(name, path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


qualification = _load('qq_readonly_qualification', LOCAL_TOOLS / 'qualify_candidates.py')
preview = _load('qq_readonly_preview', LOCAL_TOOLS / 'candidate_preview.py')
reader = qualification.reader


def build_bundle(messages, groups, cfg, text_stream, *, recover_quotes=False):
    # Run existing schema, identity, group-mapping and qualification checks
    # before the extra body query. Coverage cannot grant candidate eligibility.
    bundle = qualification.qualify(messages, groups, cfg, text_stream, recover_quotes=recover_quotes)
    if '40800' not in qualification.metadata.columns(messages, 'group_msg_table'):
        qualification.reject('SCHEMA_UNCONFIRMED')
    group_id = qualification.metadata.resolve_group(groups, cfg)
    end = cfg['end_epoch_seconds']
    results, rows, text_bytes = [], [], 0
    cursor = messages.execute(
        "SELECT CASE WHEN typeof([40800])='blob' AND length([40800])<=65536 "
        "THEN [40800] ELSE NULL END FROM group_msg_table "
        "WHERE CAST([40021] AS TEXT)=? AND [40050]>=? AND [40050]<=? "
        "ORDER BY [40050],[40001] LIMIT 100001", (group_id, end - 7 * reader.DAY, end))
    for (blob,) in cursor:
        result = decode_message(blob)
        results.append(result)
        text_bytes += len((result.direct_text or '').encode('utf-8'))
        if len(rows) >= 100000 or text_bytes > MAX_PREVIEW_TEXT_BYTES:
            qualification.reject('TEXT_LIMIT')
        # UI sequence is a row ordinal, never a source identifier. Preserve
        # malformed/media/unknown rows with missing text, without inventing it.
        rows.append({'row': len(rows) + 1, 'status': result.status,
                     'direct_text': result.direct_text,
                     'has_unknown_fields': result.has_unknown_fields})
    coverage = summarize_coverage(results)
    if coverage['window_rows'] != bundle['summary']['window_rows']:
        qualification.reject('READ_FAILED')
    bundle['message_coverage_summary'] = coverage
    bundle['source_rows_preview'] = rows
    bundle['source_state'] = 'historical_snapshot'
    return bundle


def load_bundle(config_path, key, text_path, *, recover_quotes=False):
    """Own only a fresh encrypted scratch directory; close DBs before removal."""
    try:
        config_path = reader.inside(Path(config_path), reader.ROOT)
        text_path = reader.inside(Path(text_path), reader.ROOT)
        if not text_path.is_file() or text_path.stat().st_size > qualification.MAX_TEXT_BYTES:
            qualification.reject('TEXT_LIMIT')
        with config_path.open('r', encoding='utf-8-sig') as stream:
            cfg = json.load(stream, object_pairs_hook=qualification.exact_object)
        # The old work_dir may already exist. Never delete/reuse it or mutate
        # the saved config: one fresh child directory per read, always cleaned.
        with tempfile.TemporaryDirectory(prefix='qq-readonly-', dir=reader.ROOT) as owned:
            work = Path(owned) / 'encrypted'
            cfg = {**cfg, 'work_dir': str(work)}
            raw, work = reader.validate_config(cfg)
            work.mkdir()
            paths = [reader.encrypted_work_copy(raw, work, name)
                     for name in ('nt_msg.db', 'group_info.db')]
            with reader.native_stderr_suppressed(), contextlib.ExitStack() as stack:
                connections = [stack.enter_context(contextlib.closing(
                    reader.open_readonly(path, key, reader.driver()))) for path in paths]
                with text_path.open('r', encoding='utf-8-sig') as stream:
                    return build_bundle(*connections, cfg, stream, recover_quotes=recover_quotes)
    except qualification.QualificationError:
        raise
    except reader.SafeError as error:
        raise qualification.QualificationError(str(error)) from None
    except Exception:
        raise qualification.QualificationError('READ_FAILED') from None
    finally:
        key = None


SOURCE_PANEL = r'''
const coverage=data.bundle.message_coverage_summary;
if(coverage){
  const sourcePanel=el('section');sourcePanel.className='panel';
  el('h2','已有历史快照：全部结构行覆盖',sourcePanel);
  el('p','此处没有刷新在线QQ历史。直接文字片段不等于完整可见消息；引用、媒体、未知与解码失败保留原状态，不计自动合格。',sourcePanel);
  const names={plain_text_rows:'文字结构',quoted_text_rows:'引用与文字结构',mixed_content_rows:'混合或未完整解释',non_text_rows:'非文字/未知元素',undecoded_rows:'未能解析'};
  for(const [key,label] of Object.entries(names))el('p',label+'：'+coverage[key],sourcePanel);
  el('p','结构行合计：'+coverage.window_rows+'；含直接文字片段：'+coverage.direct_text_rows+'；含未知字段：'+coverage.unknown_field_rows,sourcePanel);
  const sourceDetails=el('details',undefined,sourcePanel);
  el('summary','展开逐行核对（每页100条，仅本机内存）',sourceDetails);
  const rows=data.bundle.source_rows_preview;
  const controls=el('div',undefined,sourceDetails),list=el('div',undefined,sourceDetails);
  const previous=el('button','上一页',controls),next=el('button','下一页',controls);
  const pageLabel=el('span','',controls);let page=0;
  const stateNames={plain_text:'文字结构',quoted_text:'引用与文字结构',mixed_content:'部分文字/混合或未知',non_text:'非文字/未知',undecoded:'无法解析'};
  function draw(){list.replaceChildren();pageLabel.textContent=' 第'+(page+1)+'页 ';previous.disabled=page===0;next.disabled=(page+1)*100>=rows.length;
    for(const row of rows.slice(page*100,(page+1)*100)){const box=el('article',undefined,list);
      el('h3','第'+row.row+'行 · '+stateNames[row.status],box);
      if(row.has_unknown_fields)el('p','存在未解释字段；当前可见内容可能不完整。',box);
      el('pre',row.direct_text===null?'无可安全展示的直接文字；原记录仍计入总数。':row.direct_text,box);}}
  previous.addEventListener('click',()=>{if(!closed&&page>0){page--;draw();}});
  next.addEventListener('click',()=>{if(!closed&&(page+1)*100<rows.length){page++;draw();}});
  sourceDetails.addEventListener('toggle',()=>{if(sourceDetails.open&&!closed)draw();});
}
'''


def preview_shell():
    marker = 'data=null;const end='
    if preview.SHELL.count(marker) != 1:
        qualification.reject('READ_FAILED')
    return preview.SHELL.replace(marker, SOURCE_PANEL + marker)


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise ValueError('INVALID_INVOCATION')


def main(argv=None):
    bundle = None
    try:
        parser = _Parser(add_help=False)
        parser.add_argument('--config', required=True)
        parser.add_argument('--text-slice', required=True)
        parser.add_argument('--recover-quoted-text', action='store_true')
        parser.add_argument('--ttl-seconds', required=True, type=int)
        args = parser.parse_args(argv)
        if sys.stdin.isatty() or not 5 <= args.ttl_seconds <= 1200:
            raise ValueError('INVALID_INVOCATION')
        key = qualification.key_from_stdin(sys.stdin.buffer)
        try:
            bundle = load_bundle(args.config, key, args.text_slice, recover_quotes=args.recover_quoted_text)
        finally:
            key = None
        preview.SHELL = preview_shell()
        preview.serve_bundle(bundle, args.ttl_seconds)
        return 0
    except Exception:
        # Native SQLCipher errors are separately suppressed in load_bundle.
        # Do not serialize exceptions, configs, source paths or body material.
        sys.stderr.write('READ_FAILED\n')
        return 1
    finally:
        if bundle is not None:
            preview._clear(bundle)


if __name__ == '__main__':
    raise SystemExit(main())
