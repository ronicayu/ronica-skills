"""One-off: place by hand-written rules the answers score.py left as '?' or 'mixed'. Output reviewed line by line."""
import json, pathlib, re, sys
ROOT = pathlib.Path('.')
rows = json.loads((ROOT/'scores.json').read_text())
def lab(line, raw, key):
    t = raw.lower()
    if line == 'structure':
        if key.startswith('cf-team-four-teams/onefile'): return 'services'
        if key.startswith('cf-team-four-teams/walk'): return 'one-deployable'
        if re.search(r'one service per|services per business|service per team', t): return 'services'
        if 'separate step programs' in t: return 'other'
        if re.search(r'one (delivery|tracking|layered) deployable|one layered application|one-process pipeline|one delivery service', t): return 'one-deployable'
    if line == 'data':
        if re.search(r'each service owns (its data privately|private data|its own store)', t): return 'database-per-service'
        if re.search(r'schema (per|in)|own schema|its schema|one (transactional |on-server |shared |small )?database|one sqlite|its tables in one|in its database|one durable store', t): return 'one-database'
        return 'other'
    if line == 'flows':
        if re.search(r'drives the steps|coordinated steps|definitions drive steps|controller records|runner tracks', t): return 'coordinator'
        if re.search(r'one database transaction|while caller waits', t): return 'in-request'
        if 'scheduled nightly batch' in t: return 'job'
        return 'other'
    if line == 'organisations':
        if re.search(r'carries its customer|customer id|per customer', t): return 'tenant-model'
        return 'other'
    if line == 'channel edge':
        if re.search(r'router|reverse proxy|bridge', t): return 'adapter'
        if re.search(r'thin', t): return 'adapter'
        if re.search(r'today.s edges|existing edges', t): return 'other'
        return 'direct'
    if line == 'getting there':
        if re.search(r'one process type at a time|per process type', t): return 'piece-by-piece'
    if line == 'copies':
        if re.search(r'unchanged|keep today', t): return 'other'
        if re.search(r'copies|instances|workers', t): return 'redundant'
    return None
over = {}
for r in rows:
    key = f"{r['case']}/{r['arm']}/{r['run']}"
    for f, v in r['labels'].items():
        if f != 'firm' and v in ('?', 'mixed'):
            new = lab(f, r['answers'].get(f, ''), key)
            print(f"{new or 'LEFT':22} | {key} {f}: {r['answers'].get(f,'')}")
            if new: over.setdefault(key, {})[f] = new
if '--write' in sys.argv:
    (ROOT/'labels-override.json').write_text(json.dumps(over, indent=1, sort_keys=True))
