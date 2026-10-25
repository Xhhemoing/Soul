"""Metadata-only quote-sequence candidates; never a recovered-body claim."""
import online_source as source


def count(db,group,partitions,start,end,missing):
    targets={}
    for row in missing:
        if type(row[1]) is int and row[1]>0:
            targets.setdefault((type(row[4]).__name__,row[4],row[1]),[]).append(row[0])
    result={'quote_rows':0,'candidate_hosts':0,'distinct_candidate_targets':0,'ambiguous_hosts':0}
    matched=set()
    sql='SELECT [40850],[40027],[40021],[40030] FROM group_msg_table WHERE [40021] IN (?,?) AND [40027] IN ('+','.join('?' for _ in partitions)+') AND [40050]>=? AND [40050]<=? AND typeof([40850])=\'integer\' AND [40850]>0 LIMIT 100001'
    for row in db.execute(sql,(str(group),int(group),*partitions,start,end)):
        if result['quote_rows']>=100000:source.fail('ROW_LIMIT')
        if str(row[2])!=str(group) or row[3] not in (None,0,'0',group,str(group),int(group)):
            source.fail('GROUP_MAPPING_CONFLICT')
        result['quote_rows']+=1
        matches=targets.get((type(row[1]).__name__,row[1],row[0]),())
        if matches:
            result['candidate_hosts']+=1;matched.update(matches)
            result['ambiguous_hosts']+=int(len(matches)>1)
    result['distinct_candidate_targets']=len(matched)
    return result
