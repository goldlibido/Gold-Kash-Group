#!/usr/bin/env python3
"""Menu Builder trend layer from Spencer's private catalog (goldlibido/fb-catalog-data, read only).

  python3 -I menu_trends.py <catalog dir> <out.json> [--prev prev.json] [--sha SHA]
  python3 -I menu_trends.py <catalog dir> <out.bin> --encrypt (--salt-from menubuilder/index.html | --salt HEX) [--prev-bin old.bin] [--sha SHA] [--chef DIR --chef-sha SHA] [--force]
     (password from the MB_PASSWORD environment variable; never on the command line)

Reads data.json (saved catalog), suggestions.json (Muse suggestions, kept separate) and trends.json
(Muse's Trend Radar, passed through), plus goldlibido/chef-knowledge (--chef: the chef layer the critic and prompts use). Components are used exactly as recorded; nothing is enriched.
Exit 0 = written; 3 = catalog missing or malformed; 4 = catalog unchanged; 5 = password/page problem.
On 3 and 5 nothing is written, so the last good version stays up.
"""
import json, os, re, sys, math, itertools, collections, datetime as dt, base64

A = sys.argv[1:]
def opt(k, d=None):
    return A[A.index(k) + 1] if k in A else d
CAT, OUT = A[0], A[1]
ENC = '--encrypt' in A
RECENT_DAYS, PRIOR = 60, 10.0
FILESHA = json.loads(opt('--file-shas', '{}'))
SCHEMA = 'gk-trends/1'
RADAR_SCHEMA = '1.0'
MICHELIN_SCHEMA = '1.0'

VENUES = {
 'gli': dict(name='G-LI', cuisines={'Chinese': 1, 'Taiwanese': .8, 'Malaysian': .4, 'Fusion': .3}, kw=['peking duck', 'dim sum', 'dumpling', 'xiao long bao', 'noodle', 'wok', 'duck', 'abalone', 'chinese']),
 'baders': dict(name="Bader's Blue Crabs", cuisines={'American': 1, 'New American/Contemporary': .5, 'Spanish': .3}, kw=['crab', 'seafood', 'oyster', 'lobster', 'fried chicken', 'shrimp', 'clam', 'crab house']),
 'coppia': dict(name='Coppia', cuisines={'Italian': 1, 'Italian-American': 1, 'Mediterranean': .5}, kw=['pasta', 'pizza', 'burrata', 'truffle', 'tiramisu', 'gelato', 'risotto', 'italian']),
 'champagne': dict(name='Champagne Showers', cuisines={'French': 1, 'New American/Contemporary': .6, 'Mediterranean': .4, 'Dessert & pastry': .4}, kw=['champagne', 'caviar', 'oyster', 'brunch', 'sparkling', 'pastry', 'french']),
 'hottoroddo': dict(name='Hottoroddo', cuisines={'Japanese': 1, 'Korean': .8, 'Nikkei': .4}, kw=['binchotan', 'yakitori', 'wagyu', 'omakase', 'yakiniku', 'robata', 'japanese bbq']),
 'prazise': dict(name='Präzise', cuisines={'Central European': 1, 'American': .5, 'Swiss': .6, 'Dutch': .4}, kw=['steak', 'dry-aged', 'dry aged', 'steakhouse', 'schnitzel', 'tomahawk', 'raclette', 'pretzel']),
 'greasemonkey': dict(name='Grease Monkey', cuisines={'Fusion': 1, 'New American/Contemporary': .7, 'Thai': .5, 'Vietnamese': .5, 'Korean': .3}, kw=['wood fire', 'smoked', 'burger', 'fusion', 'thai', 'southeast asian']),
 'genies': dict(name="Genie's Bottle", cuisines={'Turkish': 1, 'Middle Eastern': 1, 'Lebanese': .9, 'Syrian': .9, 'Israeli': .7, 'Greek': .5, 'Coffee & drinks': .5, 'Dessert & pastry': .4}, kw=['turkish coffee', 'dondurma', 'baklava', 'hookah', 'kunefe', 'mezze', 'middle eastern']),
 'lowrider': dict(name='Lowrider', cuisines={'Mexican': 1, 'Nikkei': .7, 'Japanese': .5, 'Colombian': .3, 'Brazilian': .3}, kw=['taco', 'tequila', 'mezcal', 'tortilla', 'salsa', 'birria', 'masa', 'mexican']),
 'rev': dict(name='REV', cuisines={'Coffee & drinks': .7, 'New American/Contemporary': .4, 'French': .3}, kw=['cocktail', 'champagne', 'bottle', 'nightclub', 'martini', 'sparkler']),
}
TECH = {'tableside': r'tableside|table-side|at the table', 'smoked': r'smok', 'flambé or torch': r'flamb|torch|on fire|flaming', 'fermented or aged': r'ferment|dry[- ]aged|aged ',
 'grilled or charcoal': r'grill|binchotan|charcoal|robata|yakitori', 'fried': r'fried|fry|tempura|crispy', 'raw or cured': r'\braw\b|crudo|tartare|carpaccio|sashimi|cured',
 'foam': r'foam|espuma|froth', 'dry ice or nitrogen': r'liquid nitrogen|dry ice|nitro|fog', 'hand-pulled or handmade dough': r'hand[- ]pulled|handmade|hand-made|lamian|knife-cut',
 'caviar service': r'caviar', 'shaved truffle': r'truffle', 'carving': r'carv', 'layered or laminated': r'laminat|layer|croissant', 'frozen or ice cream': r'ice cream|gelato|frozen|dondurma|soft serve|sorbet',
 'steamed': r'steam', 'wood-fired': r'wood[- ]fire|wood oven|hearth', 'cheese pull or melt': r'cheese pull|melted|raclette|fondue', 'skewered': r'skewer|kebab|spie|yakitori'}
ING = set('caviar uni wagyu truffle lobster crab scallop oyster tuna salmon duck chicken pork beef lamb shrimp prawn squid octopus eel ikura roe matcha chocolate pistachio mango coconut yuzu miso sesame chili garlic ginger lemon lime strawberry vanilla caramel cheese burrata butter honey espresso coffee tea champagne tequila mezcal whisky rice noodle dumpling bread egg mushroom foie abalone avocado pretzel ricotta tahini pomegranate saffron'.split())
STOP = {'water', 'salt', 'ice', 'sauce', 'herbs', 'oil', 'garnish', 'pepper', 'black pepper', 'olive oil', 'sugar', 'flour', 'butter sauce'}
NOISE = {'marketing', 'business', 'recipe', 'christmas', 'holiday', 'thanksgiving', 'new year', 'valentine', 'viral', 'food tech', 'technology', 'sustainability', 'paris', 'nyc', 'miami', 'london', 'tokyo', 'las vegas', 'dubai'}
A64 = 'ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789-_'

def post_date(link):
    m = re.search(r'/(?:reel|reels|p|tv)/([A-Za-z0-9_-]{11})', link or '')
    if not m: return None
    pk = 0
    for ch in m.group(1): pk = pk * 64 + A64.index(ch)
    try: return dt.datetime.fromtimestamp(((pk >> 23) + 1314220021721) / 1000, dt.timezone.utc).date()
    except Exception: return None

def norm(s): return re.sub(r'\s+', ' ', (s or '').strip().lower())
def text_of(e):
    p = [e.get('title', ''), e.get('components_summary', '')]
    for d in e.get('dishes_drinks') or []: p.append(d.get('name', '')); p += d.get('components') or []
    return norm(' | '.join(x for x in p if isinstance(x, str)))

def features(e):
    f = set()
    if e.get('primary_cuisine'): f.add(('cuisine', e['primary_cuisine']))
    for s in e.get('secondary_influences') or []: f.add(('cuisine_influence', s))
    if e.get('format'): f.add(('format', e['format']))
    for t in e.get('tags') or []:
        t = norm(t)
        if t and t not in NOISE: f.add(('tag', t))
    tx = text_of(e)
    for k, rx in TECH.items():
        if re.search(rx, tx): f.add(('technique', k))
    for d in e.get('dishes_drinks') or []:
        for c in d.get('components') or []:
            c = norm(c)
            if not c or c in STOP: continue
            f.add(('component', c))
            for w in re.findall(r'[a-z][a-z-]{2,}', c):
                if w in ING: f.add(('ingredient', w))
    return f

ROE = {'roe', 'caviar', 'ikura', 'ikura roe', 'salmon roe', 'trout roe', 'caviar service', 'fish roe', 'osetra caviar'}
def grp(v): return 'roe' if v in ROE or v.endswith(' roe') or 'caviar' in v else v
def dedupe(xs):
    out, seen = [], set()
    for x in xs:
        g = grp(x['value'])
        if g not in seen: seen.add(g); out.append(x)
    return out

def beta(k, n, p0):
    a = k + PRIOR * p0; b = n - k + PRIOR * (1 - p0); return a / (a + b), a * b / ((a + b) ** 2 * (a + b + 1))

def slope(xs, ys):
    if len(xs) < 3: return None
    mx, my = sum(xs) / len(xs), sum(ys) / len(ys); sxx = sum((x - mx) ** 2 for x in xs)
    return None if sxx == 0 else sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / sxx

def fit(es, v):
    if not es: return 0.0
    s = 0.0
    for e in es:
        w = v['cuisines'].get(e.get('primary_cuisine'), 0)
        w = max([w] + [0.5 * v['cuisines'].get(x, 0) for x in e.get('secondary_influences') or []])
        tx = text_of(e) + ' ' + ' '.join(norm(t) for t in e.get('tags') or [])
        if any(k in tx for k in v['kw']): w = max(w, 0.4)
        s += w
    return round(s / len(es), 3)

def cite(e, full=False):
    c = dict(n=e.get('n'), title=e.get('title'), permalink=e.get('permalink'), cuisine=e.get('primary_cuisine'))
    if full: c.update(location=e.get('location'), format=e.get('format'), dishes=[dict(name=d.get('name'), components=d.get('components') or []) for d in e.get('dishes_drinks') or []])
    return c

def stage(r):
    if r['p_rising'] <= 0.2 and r['earlier'] >= 4: return 'cooling'
    if r['p_rising'] >= 0.8 and r['earlier'] <= 1 and r['recent'] >= 2: return 'emerging'
    if r['p_rising'] >= 0.9 and (r['momentum'] or 0) >= 1.5: return 'accelerating'
    if r['p_rising'] >= 0.7: return 'rising'
    if r['share_recent'] >= 0.15 and (r['slope'] or 0) <= 0: return 'peaking'
    return 'steady'

def load_catalog():
    flags = []
    try: data = json.load(open(os.path.join(CAT, 'data.json'), encoding='utf-8'))
    except Exception as x: return None, None, None, ['data.json missing or unreadable: %s' % x], None
    E = data.get('entries')
    if not isinstance(E, list) or not E or not all(isinstance(e, dict) and 'permalink' in e and 'n' in e for e in E):
        return None, None, None, ['data.json has an unexpected shape (no entries with n and permalink)'], None
    sugg = radar = None
    try:
        sugg = json.load(open(os.path.join(CAT, 'suggestions.json'), encoding='utf-8'))
        if not isinstance(sugg.get('entries'), list): flags.append('suggestions.json has an unexpected shape; suggestions skipped'); sugg = None
    except FileNotFoundError: flags.append('suggestions.json not published; skipped')
    except Exception as x: flags.append('suggestions.json unreadable (%s); skipped' % x)
    try:
        radar = json.load(open(os.path.join(CAT, 'trends.json'), encoding='utf-8'))
        if radar.get('schema_version') != RADAR_SCHEMA: flags.append('trends.json schema_version is %r, expected %r: keeping the last good Trend Radar' % (radar.get('schema_version'), RADAR_SCHEMA)); radar = None
    except FileNotFoundError: flags.append('trends.json not published; keeping the last good Trend Radar')
    except Exception as x: flags.append('trends.json unreadable (%s); keeping the last good Trend Radar' % x); radar = None
    mich = None
    try:
        mich = json.load(open(os.path.join(CAT, 'michelin-menus.json'), encoding='utf-8'))
        if mich.get('schema_version') != MICHELIN_SCHEMA or not isinstance(mich.get('restaurants'), list):
            flags.append('michelin-menus.json schema_version is %r, expected %r: keeping the last good Michelin menus' % (mich.get('schema_version'), MICHELIN_SCHEMA)); mich = None
    except FileNotFoundError: flags.append('michelin-menus.json not published; keeping the last good Michelin menus')
    except Exception as x: flags.append('michelin-menus.json unreadable (%s); keeping the last good Michelin menus' % x); mich = None
    return data, sugg, radar, flags, mich

CHEF_SCHEMA_MAJOR = '1'
def load_chef(d, sha, flags, prev):
    """Chef knowledge (goldlibido/chef-knowledge, read only): every module listed in index.json, passed through unchanged.
    On a missing repo, a missing or malformed module or an unexpected schema_version, keep the last good copy and flag it."""
    last = (prev or {}).get('chef')
    def keep(why):
        flags.append('chef-knowledge: %s; keeping the last good copy' % why if last else 'chef-knowledge: %s; none loaded yet' % why)
        return dict(last, stale=True, stale_reason=why) if last else None
    if not d: return keep('not fetched (add chef-knowledge to the token)') if last else None
    try: idx = json.load(open(os.path.join(d, 'index.json'), encoding='utf-8'))
    except Exception as x: return keep('index.json missing or unreadable (%s)' % x)
    if str(idx.get('schema_version', '')).split('.')[0] != CHEF_SCHEMA_MAJOR: return keep('index.json schema_version is %r, expected 1.x' % idx.get('schema_version'))
    mods = {}
    for m in idx.get('modules') or []:
        f = m.get('file', '')
        if not re.match(r'^[a-z0-9_-]+/[a-z0-9_-]+\.json$', f): continue
        try: o = json.load(open(os.path.join(d, f), encoding='utf-8'))
        except Exception as x: return keep('%s missing or unreadable (%s)' % (f, x))
        if not isinstance(o, dict) or ('schema_version' in o and str(o['schema_version']).split('.')[0] != CHEF_SCHEMA_MAJOR): return keep('%s has an unexpected schema_version' % f)
        mods[f[:-5]] = o
    for need in ('critic/rubric', 'palate/spencer', 'umami/multipliers'):
        if need not in mods: return keep('%s.json missing' % need)
    return dict(repo='goldlibido/chef-knowledge', sha=sha or '', updated=idx.get('updated'), contract=idx.get('contract'), modules=mods, stale=False)

def analyse(data, sugg, radar, flags, prev, mich=None):
    E = data['entries']
    F = {id(e): features(e) for e in E}
    D = {id(e): post_date(e.get('permalink')) for e in E}
    ds = [d for d in D.values() if d]
    maxd = max(ds); cut = maxd - dt.timedelta(days=RECENT_DAYS)
    rec = [e for e in E if D[id(e)] and D[id(e)] > cut]; ear = [e for e in E if D[id(e)] and D[id(e)] <= cut]
    N, nr, ne = len(E), len(rec), len(ear)
    allc = collections.Counter(f for e in E for f in F[id(e)])
    rc = collections.Counter(f for e in rec for f in F[id(e)]); ec = collections.Counter(f for e in ear for f in F[id(e)])
    months = sorted({(d.year, d.month) for d in ds if d > maxd - dt.timedelta(days=365)})
    mtot = collections.Counter((d.year, d.month) for d in ds)
    mfeat = collections.defaultdict(collections.Counter)
    for e in E:
        d = D[id(e)]
        if d: mfeat[(d.year, d.month)].update(F[id(e)])
    # recent posts are annotated a little more richly; scale recent shares down by the density ratio so every feature does not "rise"
    rho = (sum(len(F[id(e)]) for e in rec) / max(1, nr)) / (sum(len(F[id(e)]) for e in ear) / max(1, ne))
    sig = []
    for f, k in allc.items():
        if k < 2: continue
        p0 = k / N; mr, vr = beta(rc[f], nr, p0); me, ve = beta(ec[f], ne, p0)
        mr, vr = mr / rho, vr / rho ** 2
        z = (mr - me) / math.sqrt(vr + ve) if vr + ve > 0 else 0
        pr = 0.5 * (1 + math.erf(z / math.sqrt(2)))
        xs, ys = [], []
        for i, ym in enumerate(months):
            if mtot[ym] >= 5: xs.append(i); ys.append(mfeat[ym][f] / mtot[ym])
        sl = slope(xs, ys); sr = rc[f] / nr if nr else 0
        r = dict(family=f[0], value=f[1], total=k, recent=rc[f], earlier=ec[f], share_recent=round(sr, 4), share_earlier=round(ec[f] / ne, 4) if ne else 0,
                 momentum=round(mr / me, 2) if me > 0 else None, p_rising=round(pr, 3), slope=round(sl, 4) if sl is not None else None,
                 forecast_90d=round(max(0.0, min(1.0, mr + 3 * (sl or 0))), 4),
                 confidence='High' if (pr >= .95 and rc[f] >= 8) or (pr <= .05 and ec[f] >= 8) else 'Medium' if (pr >= .8 and rc[f] >= 4) or (pr <= .2 and ec[f] >= 4) else 'Low')
        if f[0] == 'technique': r['pattern'] = TECH[f[1]]
        r['stage'] = stage(r)
        # lead score: rising, evidenced, not yet saturated (be early, not first-and-alone)
        r['lead'] = round(r['p_rising'] * min(1, rc[f] / 4) * (1 - min(1, sr / 0.3)), 3) if r['stage'] in ('emerging', 'accelerating', 'rising') else 0
        r['examples'] = [e['n'] for e in sorted([e for e in E if f in F[id(e)]], key=lambda e: D[id(e)] or dt.date.min, reverse=True)[:4]]
        sig.append(r)
    # Muse's radar confirms a signal when its text names it
    rtext = norm(' '.join(json.dumps(x) for x in (radar or {}).get('rising', []) + (radar or {}).get('create_next', [])))
    for r in sig:
        r['radar_confirms'] = bool(rtext) and r['family'] in ('ingredient', 'technique', 'component', 'format') and len(r['value']) > 3 and r['value'].split(' or ')[0] in rtext
    act = ('ingredient', 'technique', 'component')
    rising = [r for r in sig if r['stage'] in ('emerging', 'accelerating', 'rising') and r['family'] in act and r['recent'] >= 2]
    # white space: two rising signals that almost never meet in the saved posts -> a combination to lead with
    ws = []
    for a, b in itertools.combinations(sorted(rising, key=lambda r: -r['lead'])[:30], 2):
        if a['family'] == b['family'] == 'component' or a['value'] in b['value'] or b['value'] in a['value'] or grp(a['value']) == grp(b['value']): continue
        fa, fb = (a['family'], a['value']), (b['family'], b['value'])
        both = [e for e in E if fa in F[id(e)] and fb in F[id(e)]]
        if len(both) > 1: continue
        ea = [e for e in E if fa in F[id(e)]]; eb = [e for e in E if fb in F[id(e)]]
        vfit = sorted(((k, round((fit(ea, v) + fit(eb, v)) / 2, 3)) for k, v in VENUES.items()), key=lambda x: -x[1])
        score = round(math.sqrt(a['p_rising'] * b['p_rising']) * (a['lead'] + b['lead']) / 2 * (1.15 if a['radar_confirms'] or b['radar_confirms'] else 1), 3)
        ws.append(dict(a=[a['family'], a['value']], b=[b['family'], b['value']], together=len(both), score=score, venues=[dict(venue=k, fit=f) for k, f in vfit[:3] if f >= 0.3],
                       evidence=[x['n'] for x in (ea[:2] + eb[:2])]))
    ws.sort(key=lambda x: -x['score'])
    seenp, ws2 = set(), []
    for w in ws:  # one card per pair of ideas (caviar the ingredient and caviar the component are one idea)
        kp = tuple(sorted((grp(w['a'][1]), grp(w['b'][1]))))
        if kp not in seenp: seenp.add(kp); ws2.append(w)
    ws = ws2
    # per venue lanes
    ven = {}
    for k, v in VENUES.items():
        lane = [e for e in E if fit([e], v) >= 0.5]
        lr = [e for e in lane if D[id(e)] and D[id(e)] > cut]; le = [e for e in lane if D[id(e)] and D[id(e)] <= cut]
        cr = collections.Counter(f for e in lr for f in F[id(e)] if f[0] in act); ce = collections.Counter(f for e in le for f in F[id(e)] if f[0] in act)
        lane_up, lane_down = [], []
        for f in set(cr) | set(ce):
            srr = cr[f] / max(1, len(lr)); see = (ce[f] + .5) / (len(le) + 1)
            if cr[f] >= 2 and srr > 1.5 * see: lane_up.append(dict(family=f[0], value=f[1], recent=cr[f], earlier=ce[f], examples=[e['n'] for e in lr if f in F[id(e)]][:3]))
            if ce[f] >= 3 and srr < 0.5 * (ce[f] / max(1, len(le))): lane_down.append(dict(family=f[0], value=f[1], recent=cr[f], earlier=ce[f]))
        lane_up.sort(key=lambda x: (-x['recent'], x['earlier'])); lane_down.sort(key=lambda x: -x['earlier']); lane_up = dedupe(lane_up); ups = {grp(x['value']) for x in lane_up}; lane_down = [x for x in dedupe(lane_down) if grp(x['value']) not in ups]
        glob = []
        for r in sorted(rising, key=lambda r: -r['lead']):
            es = [e for e in E if (r['family'], r['value']) in F[id(e)]]
            fv = fit(es, v)
            if fv >= 0.35: glob.append(dict(family=r['family'], value=r['value'], stage=r['stage'], lead=r['lead'], fit=fv, radar_confirms=r['radar_confirms']))
        sv = None
        if sugg:
            hits = [e for e in sugg['entries'] if isinstance(e, dict) and fit([e], v) >= 0.5]
            sv = [dict(id=e.get('suggestion_id'), title=e.get('title'), permalink=e.get('permalink'), cuisine=e.get('primary_cuisine'), score=e.get('score'), why=e.get('why_it_fits'),
                       dishes=[dict(name=d.get('name'), components=d.get('components') or []) for d in e.get('dishes_drinks') or []]) for e in hits][:10]
        ven[k] = dict(name=v['name'], lane=dict(entries=len(lane), recent=len(lr), earlier=len(le)), rising_in_lane=lane_up[:8], cooling_in_lane=lane_down[:6],
                      catalog_rising_with_fit=dedupe(glob)[:8], white_space=[w for w in ws if any(x['venue'] == k for x in w['venues'])][:5], suggestions=sv)
    # new since the last run (by entry id), first-seen dates carried forward
    seen_prev = set((prev or {}).get('seen', []))
    key = lambda e: str(e.get('id') or e.get('permalink'))
    new = [e for e in E if seen_prev and key(e) not in seen_prev]
    first_seen = dict((prev or {}).get('first_seen', {}))
    today = dt.date.today().isoformat()
    for e in E: first_seen.setdefault(key(e), today)
    recent_saves = sorted(E, key=lambda e: (first_seen.get(key(e), ''), D[id(e)] or dt.date.min), reverse=True)[:24]
    if radar is None and prev and prev.get('radar'): radar_out = dict(prev['radar'], stale=True)
    elif radar is None: radar_out = None
    else: radar_out = {k: radar.get(k) for k in ('schema_version', 'title', 'updated', 'cadence', 'source', 'scoring', 'rising', 'cooling', 'evergreen_rituals', 'create_next')}
    # the whole saved catalog, components exactly as recorded, with the venues each post fits
    catalog = []
    for e in sorted(E, key=lambda e: e.get('n') or 0, reverse=True):  # newest save first (entry number)
        c = cite(e, True); c.update(first_seen=first_seen.get(key(e)), posted=str(D[id(e)]) if D[id(e)] else None, course=e.get('course_type'), tags=[t for t in (e.get('tags') or [])][:12],
                                    confidence=e.get('confidence'), fits=[k for k, v in VENUES.items() if fit([e], v) >= 0.5])
        catalog.append(c)
    if mich is None and prev and prev.get('michelin'): mich_out = dict(prev['michelin'], stale=True)
    elif mich is None: mich_out = None
    else: mich_out = {k: mich.get(k) for k in ('schema_version', 'title', 'updated', 'source_note', 'coverage', 'restaurants')}
    S = None
    if sugg:
        S = dict(title=sugg.get('title'), updated=sugg.get('updated'), separate_from=sugg.get('separate_from'), entry_count=len(sugg['entries']), cuisine_counts=sugg.get('cuisine_counts'),
                 entries=[dict(id=e.get('suggestion_id'), status=e.get('status'), discovered=e.get('discovered'), title=e.get('title'), permalink=e.get('permalink'), cuisine=e.get('primary_cuisine'), location=e.get('location'),
                               score=e.get('score'), confidence=e.get('confidence'), why=e.get('why_it_fits'), dishes=[dict(name=d.get('name'), components=d.get('components') or []) for d in e.get('dishes_drinks') or []],
                               fits=[k for k, v in VENUES.items() if fit([e], v) >= 0.5]) for e in sugg['entries'] if isinstance(e, dict)])
    sig.sort(key=lambda r: (-r['lead'], -r['p_rising']))
    return dict(schema=SCHEMA, generated=dt.datetime.now(dt.timezone.utc).isoformat(timespec='seconds'), source=dict(repo='goldlibido/fb-catalog-data', sha=opt('--sha', ''), catalog_updated=data.get('updated'), files=FILESHA),
        flags=flags, counts=dict(entries=N, dishes=sum(len(e.get('dishes_drinks') or []) for e in E), dated=len(ds), recent=nr, earlier=ne, new_since_last=len(new)),
        window=dict(recent_days=RECENT_DAYS, latest_post=str(maxd), months={'%d-%02d' % ym: mtot[ym] for ym in months}),
        signals=([r for r in sig if r['family'] != 'cuisine_influence' and r['stage'] != 'steady'] + [r for r in sig if r['family'] != 'cuisine_influence' and r['stage'] == 'steady' and r['total'] >= 10])[:300],
        white_space=ws[:24], venues=ven, radar=radar_out, suggestions=S,
        catalog=catalog, michelin=mich_out, chef=load_chef(opt('--chef'), opt('--chef-sha'), flags, prev),
        new_entries=[cite(e, True) for e in new[:30]], recent_saves=[dict(cite(e, True), first_seen=first_seen.get(key(e))) for e in recent_saves],
        catalog_index={str(e['n']): [e.get('title'), e.get('permalink')] for e in E},
        method=dict(time='Post date decoded from each Instagram shortcode (not the save date); first_seen dates record when the Menu Builder first saw each save.',
            momentum='Recent share (last %d days of post dates) over earlier share, each Beta-smoothed toward the overall share (prior %g posts).' % (RECENT_DAYS, PRIOR),
            p_rising='Probability the recent share is above the earlier share (normal approximation of the two Beta posteriors).',
            forecast='90-day share = smoothed recent share + 3 x the monthly OLS slope of the last 12 months, clipped to 0-100%.',
            lead='Lead score = P(rising) x evidence (recent posts / 4, capped) x headroom (1 - recent share / 30%). High means rising, real, and not yet everywhere.',
            white_space='Two rising signals that meet in at most one saved post: a combination nobody in the catalog is doing yet. Mapped to the venues whose lane fits both.',
            limits='A few hundred saved posts show what one person saves, not the market. These are leads for menu R&D, not forecasts of sales. Muse suggestions and Muse radar are kept separate from the saved catalog and never counted in it.'),
        seen=[key(e) for e in E], first_seen=first_seen)

def kdf(salt):
    from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC
    from cryptography.hazmat.primitives import hashes
    pw = os.environ.get('MB_PASSWORD')
    if not pw: sys.exit('MB_PASSWORD is not set')
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=32, salt=salt, iterations=310000).derive(pw.encode())

def main():
    key = prev = None
    if ENC:
        from cryptography.hazmat.primitives.ciphers.aead import AESGCM
        if opt('--salt-from'):  # the Menu Builder gate page: payload = salt(16) + iv(12) + encrypted page
            g = open(opt('--salt-from'), encoding='utf-8').read()
            m = re.search(r'<script id="payload" type="application/octet-stream">([A-Za-z0-9+/=\s]+)</script>', g)
            if not m: print('NOT UPDATED: no payload in', opt('--salt-from')); return 5
            pl = base64.b64decode(m.group(1)); key = kdf(pl[:16])
            try: AESGCM(key).decrypt(pl[16:28], pl[28:], None)
            except Exception: print('NOT UPDATED: MB_PASSWORD does not unlock the Menu Builder page; update the secret'); return 5
        else:
            key = kdf(bytes.fromhex(opt('--salt')))
        pb = opt('--prev-bin')
        if pb and os.path.exists(pb):
            try:
                raw = open(pb, 'rb').read(); pt = AESGCM(key).decrypt(raw[:12], raw[12:], None)
                if pt[:2] == b'\x1f\x8b':
                    import gzip; pt = gzip.decompress(pt)
                prev = json.loads(pt)
            except Exception as x: print('previous live data could not be read (%s); starting fresh' % x)
    elif opt('--prev') and os.path.exists(opt('--prev')):
        prev = json.load(open(opt('--prev')))
    data, sugg, radar, flags, mich = load_catalog()
    if data is None:
        print('NOT UPDATED (last good version stays):', '; '.join(flags)); return 3
    cs = opt('--chef-sha') or ''  # no chef fetched this run: don't rebuild just for that (the last good copy stays in live.bin)
    chef_same = (not cs) or ((prev or {}).get('chef') or {}).get('sha', '') == cs
    if prev and prev.get('source', {}).get('sha') and prev['source']['sha'] == opt('--sha') and chef_same and '--force' not in A:
        print('catalog and chef knowledge unchanged (%s); nothing to do' % opt('--sha')[:7]); return 4
    T = analyse(data, sugg, radar, flags, prev, mich)
    body = json.dumps(T, ensure_ascii=False, separators=(',', ':'), default=str).encode('utf-8')
    if ENC:  # live file v2: gzip inside the encryption (the page unpacks it); the catalog and Michelin menus make it large
        import gzip
        body = gzip.compress(body, 9, mtime=0)
    if ENC:
        import secrets
        iv = secrets.token_bytes(12); open(OUT, 'wb').write(iv + AESGCM(key).encrypt(iv, body, None))
    else:
        open(OUT, 'wb').write(body)
    ch = T.get('chef') or {}
    print('chef knowledge: %s' % ('%d modules at %s%s' % (len(ch.get('modules') or {}), (ch.get('sha') or '?')[:7], ' (STALE: %s)' % ch.get('stale_reason') if ch.get('stale') else '') if ch else 'none'))
    print('trends: %d entries, %d signals, %d white-space leads, %d new since last; flags: %s' % (T['counts']['entries'], len(T['signals']), len(T['white_space']), T['counts']['new_since_last'], '; '.join(flags) or 'none'))
    return 0

if __name__ == '__main__':
    sys.exit(main())
