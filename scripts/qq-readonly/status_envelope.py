"""Recognize only evidenced40600status fields; no text or recursive recovery."""
from message_coverage import _fields


def classify(raw,message_time):
    if type(raw) is not bytes:return ('unavailable','unknown_time','unknown_marker')
    if len(raw)>65536:return ('over_limit','unknown_time','unknown_marker')
    try:
        fields=list(_fields(raw))
        if len(fields)==1 and fields[0][0]==40600 and fields[0][1]==2:
            fields=list(_fields(fields[0][2]))
        values={}
        for number,wire,value in fields:
            if number not in (42211,42261) or wire!=0 or number in values:
                return ('unrecognized','unknown_time','unknown_marker')
            values[number]=value
        if not values:return ('unrecognized','unknown_time','unknown_marker')
        timestamp=values.get(42211)
        marker=values.get(42261)
        return ('known_status_only','missing_time' if timestamp is None else 'zero_time' if timestamp==0 else
                'same_time' if timestamp==message_time else 'other_time',
                'missing_marker' if marker is None else 'zero_marker' if marker==0 else 'nonzero_marker')
    except Exception:
        return ('malformed','unknown_time','unknown_marker')


def shape(raw):
    """Wire tags/byte-field lengths only, never values or decoded strings.

    Scalar size0 is an unmeasured-size sentinel, not its encoded length/value.
    """
    if type(raw) is not bytes or len(raw)>65536:return []
    try:
        fields=list(_fields(raw))
        if len(fields)==1 and fields[0][0]==40600 and fields[0][1]==2:
            fields=list(_fields(fields[0][2]))
        if len(fields)>16:return []
        return [{'tag':number,'wire':wire,'size':len(value) if type(value) is bytes else 0}
                for number,wire,value in fields]
    except Exception:
        return []
