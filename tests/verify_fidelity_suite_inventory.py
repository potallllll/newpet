"""Check the supplied CI list against actual real-UI entry points and reviewed sample mappings."""
import ast
from collections import Counter
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parent.parent

def require_exact(values,runnable,mapped):
    duplicates=[k for k,n in Counter(values).items() if n!=1]
    if duplicates or not runnable or set(values)!=runnable or set(values)!=mapped:
        raise ValueError(f'Incomplete or mismatched real-UI inventory: duplicates={duplicates}, missing={sorted(runnable-set(values))}, unexpected={sorted(set(values)-runnable)}, unindexed={sorted(set(values)-mapped)}, extra-index={sorted(mapped-set(values))}')

def source_index():
    mod=ast.parse((ROOT/'scripts/index_faithful_review_evidence.py').read_text(encoding='utf-8'))
    node,=[a.value for a in mod.body if isinstance(a,ast.Assign) and any(isinstance(t,ast.Name) and t.id=='SUITES' for t in a.targets)]
    assert isinstance(node,ast.Dict)
    keys=[ast.literal_eval(k) for k in node.keys]
    assert len(keys)==len(set(keys)), 'duplicate reviewed suite key'
    return set(keys)

if __name__=='__main__':
    actual={p.name.removeprefix('verify_faithful_').removesuffix('.py') for p in (ROOT/'tests').glob('verify_faithful_*_ui.py')}
    if (ROOT/'tests/verify_faithful_shop.py').is_file():actual.add('shop')
    jobs=sys.argv[1:];index=source_index()
    require_exact(jobs,actual,index)
    for broken in (jobs[:-1],jobs+[jobs[0]],jobs+['absent_ui']):
        try:require_exact(broken,actual,index)
        except ValueError:pass
        else:raise AssertionError('inventory accepted an omitted, duplicate or unknown suite')
    print(f'PASS exact CI inventory: {len(jobs)} executable UI suites and {len(index)} reviewed mappings; omission, duplicate and unknown rejected.')
