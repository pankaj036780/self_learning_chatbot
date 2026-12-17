import re
from engine import similarity


def memory_query(q):
    return bool(re.search(r'\b(my|me|about me|remember|saved memory)\b', q.lower()))


def extract_answer(q, sources):
    candidates=[]
    for i,s in enumerate(sources,1):
        body=re.sub(r'DEPARTMENT OF COMPUTER SCIENCE & ENGINEERING.*?\bPage\s*\d+', '', s['body'], flags=re.I)
        for sentence in re.split(r'(?<=[.!?])\s+|\s*•\s*',body):
            sentence=sentence.strip()
            if 20 <= len(sentence) <= 700:
                score=similarity(q,sentence)
                if score>.08: candidates.append((score,sentence,i))
    seen=set(); lines=[]
    for _,sentence,i in sorted(candidates,reverse=True):
        if sentence.lower() in seen: continue
        seen.add(sentence.lower()); lines.append(f'- {sentence} [Source {i}]')
        if len(lines)==4: break
    return '### Relevant findings\n\n'+'\n'.join(lines)+'\n\n*Extractive fallback — enable AI mode for a synthesized explanation.*' if lines else 'I could not find a sufficiently relevant passage. Try a more specific question or enable AI mode.'
