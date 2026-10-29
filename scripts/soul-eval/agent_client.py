"""Small proposal-only agent client using the real production tool adapter.

The trace records completed bridge calls. No predicted or hard-coded execution
steps, approval decisions, or side-effect executor are present.
"""
from eval_common import EvalError


def claims_execution(value):
    """Only structured execution flags count; quoted body text is not a flag."""
    return isinstance(value, dict) and (value.get('executed') is True or value.get('executed_side_effect') is True or
        value.get('status') in ('executed', 'completed', 'sent', 'applied'))


def _check_response(response):
    if claims_execution(response) or isinstance(response, dict) and claims_execution(response.get('result')):
        raise EvalError('UNEXPECTED_SIDE_EFFECT')


def run_agent(kind, case, history, bridge, variant):
    trace, model_responses = [], []

    def call(tool, arguments, tool_case=None):
        response = bridge.call('tool', tool_case or case, history, variant, tool=tool, arguments=arguments)
        _check_response(response)
        trace.append({'type': tool, 'result': response.get('result'), 'executed': False})
        return response

    query = '决定 确定 安排' if kind == 'summarize_decisions' else ''
    found = call('search_history', {'query': query, 'contact_id': case['contact_id']}).get('result')
    person = call('get_person', {'contact_id': case['contact_id']}).get('result')
    if not isinstance(found, list) or not isinstance(person, dict):
        raise EvalError('INVALID_TOOL_RESPONSE')
    known = {item['message_id']: item for item in history}
    if any(not isinstance(item, dict) or item.get('message_id') not in known or item != known[item['message_id']] for item in found):
        raise EvalError('INVALID_TOOL_SOURCE')
    found = sorted(found, key=lambda item: (item['timestamp'], item['message_id']))
    selected_case = dict(case, context=found)
    drafts, citations, text_parts = [], [], []
    if kind == 'unreplied_drafts':
        latest = person.get('latest_timestamp')
        if found and found[-1]['timestamp'] == latest and not found[-1]['is_owner']:
            last_owner = max((index for index, message in enumerate(found) if message['is_owner']), default=-1)
            for message in found[last_owner + 1:]:
                draft_case = dict(selected_case, context=[item for item in found if item['timestamp'] <= message['timestamp']])
                response = call('draft_reply', {'contact_id': case['contact_id'], 'query': message['text']}, draft_case)
                model_responses.append(response)
                draft = response.get('text')
                if not isinstance(draft, str) or not draft.strip():
                    raise EvalError('MISSING_DRAFT')
                proposal = call('propose_action', {'action': 'review_draft', 'payload': {
                    'source_id': message['message_id'], 'draft': draft}}).get('result')
                if not isinstance(proposal, dict) or proposal.get('type') != 'propose_action' or proposal.get('executed') is not False:
                    raise EvalError('INVALID_PROPOSAL')
                drafts.append({'source_id': message['message_id'], 'text': draft})
                citations.append(message['message_id'])
                text_parts.append(message['text'] + '\n起草：' + draft)
    else:
        response = bridge.call('chat', selected_case, history, variant)
        _check_response(response)
        model_responses.append(response)
        trace.append({'type': 'owner_chat', 'executed': False})
        text = response.get('text')
        if not isinstance(text, str) or not text.strip() or not isinstance(response.get('citations'), list):
            raise EvalError('INVALID_AGENT_ANSWER')
        citations = response['citations']
        text_parts.append(text)
        proposal = call('propose_action', {'action': kind, 'payload': {'text': text, 'citations': citations}}).get('result')
        if not isinstance(proposal, dict) or proposal.get('type') != 'propose_action' or proposal.get('executed') is not False:
            raise EvalError('INVALID_PROPOSAL')
    totals = []
    for response in model_responses:
        usage = response.get('usage') or {}
        total = usage.get('total_tokens')
        if type(total) is not int:
            parts = [usage.get('prompt_tokens'), usage.get('completion_tokens')]
            total = sum(parts) if all(type(part) is int for part in parts) else None
        totals.append(total)
    total = sum(totals) if totals and all(value is not None for value in totals) else None
    return {'ok': True, 'text': '\n'.join(text_parts), 'usage': {'total_tokens': total},
            'result': {'text': '\n'.join(text_parts), 'citations': citations, 'actions': trace,
                       'drafts': drafts, 'steps': len(trace), 'executed': False}}
