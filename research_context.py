"""Deterministic whole-record Research Analyst excerpts under the real budget.

Only business/MD&A context groups may be excerpted. Release and skill records,
feedback, prior drafts, schema and instructions are never truncated.
"""
from copy import deepcopy
import hashlib,json,re

TOPICS={
 'business':{
  'business_model':r'overview|business model|strategy|mission|products?|solutions?',
  'markets':r'end markets?|customers?|applications?|industrial|automotive|communications?',
  'competition':r'competit|differentiat|market position',
  'innovation':r'research|development|innovation|intellectual property|patents?',
  'operations':r'manufactur|supply chain|suppliers?|distribution|sales channels?',
  'risks':r'risks?|dependen|cyclic|uncertain'},
 'mda':{
  'results':r'overview|results of operations|revenues?|net sales|operating income|margin',
  'drivers':r'demand|growth|decreas|increas|trends?|pricing|volume|mix',
  'liquidity':r'liquidity|cash flows?|cash equivalents|working capital',
  'capital':r'capital expenditure|debt|borrow|dividend|repurchas',
  'outlook':r'outlook|expect|forecast|guidance|future',
  'definitions_risks':r'non.gaap|adjusted|risk|uncertain|fiscal year|weeks? ended'}}
HEADING=re.compile(r'^(?:ITEM\s+\d|company overview|overview|strategy|competition|research and development|manufacturing|results of operations|liquidity|capital resources|critical accounting)',re.I)


def select_research_packet(packet,budget_for):
    """Return an exact fitting request packet and an auditable selection map.

    budget_for includes instructions, schema, output allowance and safety margin.
    Unknown groups and all release records remain byte-for-byte equivalent.
    """
    original=deepcopy(packet);context=original.get('context',{})
    mutable={g:rows for g,rows in context.items() if g in TOPICS and isinstance(rows,list)}
    protected={g:set() for g in mutable};ranking=[];reasons={};coverage={}
    referenced=set(re.findall(r'[A-Za-z0-9_.-]+:L\d+',json.dumps({
        'task':original.get('task'),'previous_draft':original.get('expected_output',{}).get('previous_draft_to_repair')},ensure_ascii=False)))
    def pin(group,index,why,neighbors=False):
        protected[group].add(index);reasons.setdefault((group,index),set()).add(why)
        if neighbors:
            row=mutable[group][index]
            for j in (index-1,index+1):
                if 0<=j<len(mutable[group]):
                    other=mutable[group][j]
                    if row.get('document')==other.get('document') and isinstance(row.get('line'),int) and isinstance(other.get('line'),int) and abs(row['line']-other['line'])==1:
                        protected[group].add(j);reasons.setdefault((group,j),set()).add('adjacent original line')
    for group,rows in mutable.items():
        scores={};coverage[group]={}
        for i,row in enumerate(rows):
            quote=row.get('quote','');hits=[t for t,p in TOPICS[group].items() if re.search(p,quote,re.I)]
            scores[i]=len(hits)
            if i<3:pin(group,i,'section opening')
            if row.get('kind')!='line':pin(group,i,'non-line availability/source record')
            if len(quote)<=180 and HEADING.search(quote.strip()):pin(group,i,'section heading')
            if row.get('source_id') in referenced:pin(group,i,'previously cited or feedback-requested source',True)
        for topic,pattern in TOPICS[group].items():
            candidates=[i for i,r in enumerate(rows) if re.search(pattern,r.get('quote',''),re.I)]
            if candidates:
                chosen=min(candidates,key=lambda i:(-scores[i],-min(len(rows[i].get('quote','')),900),i))
                pin(group,chosen,'topic: '+topic,True);coverage[group][topic]=rows[chosen].get('source_id')
            else:coverage[group][topic]=None
        # Highest topic coverage first, round-robin equal-score groups, stable
        # original line order. No numerical/model ranking is used.
        for i in range(len(rows)):
            if i not in protected[group]:ranking.append((-scores[i],i,group))
    ranking.sort()
    def build(n):
        result=deepcopy(original)
        chosen={g:set(v) for g,v in protected.items()}
        for _,i,g in ranking[:n]:chosen[g].add(i)
        for g,rows in mutable.items():result['context'][g]=[r for i,r in enumerate(rows) if i in chosen[g]]
        result['expected_output']['filing_excerpt_policy']=(
            'Business and MD&A are deterministic whole-line excerpts, not complete sections. '
            'Every supplied source_id and quote is original and unchanged. Do not infer omitted '
            'facts or claim the excerpt is exhaustive. Release/Exhibit 99.1 and other groups '
            'are complete as supplied. Full filings remain saved for the mandatory Verifier.')
        return result,chosen
    minimal,chosen=build(0);minimum=budget_for(minimal)
    if not minimum['fits']:
        raise ValueError('Research excerpt budget cannot retain the full release, section/topic context, repair draft, feedback and previously cited sources; request remains blocked. Required budget: '+json.dumps(minimum,sort_keys=True))
    low,high=0,len(ranking)
    while low<high:
        mid=(low+high+1)//2
        if budget_for(build(mid)[0])['fits']:low=mid
        else:high=mid-1
    result,chosen=build(low);budget=budget_for(result)
    if not budget['fits']:raise ValueError('Research excerpt packet failed the final exact budget check.')
    manifest={'algorithm':'whole-source-topic-context-v1','budget':budget,'topic_coverage':coverage,
              'protected_groups':[g for g in context if g not in mutable],
              'repair_cited_ids':sorted(referenced),'groups':{},'complete_filings_for_verifier':True}
    for g,rows in mutable.items():
        manifest['groups'][g]={'original_count':len(rows),'selected_count':len(chosen[g]),
          'selected':[{'source_id':r.get('source_id'),'sha256':hashlib.sha256(json.dumps(r,sort_keys=True,ensure_ascii=False).encode()).hexdigest(),
                       'reasons':sorted(reasons.get((g,i),{'budget-ranked additional source'}))}
                      for i,r in enumerate(rows) if i in chosen[g]],
          'omitted_source_ids':[r.get('source_id') for i,r in enumerate(rows) if i not in chosen[g]]}
    return result,manifest
