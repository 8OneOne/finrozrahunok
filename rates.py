#!/usr/bin/env python3
"""Оновлює курси, інфляцію та ціни пального з minfin.com.ua і bank.gov.ua,
а ціни на АЗС Польщі з tankoapp.com та benzynamapa.pl.
Виклик: python3 -I tools/rates.py поточний.json новий.json
Поля, яких не вдалося отримати або які виглядають хибними, лишаються попередніми."""
import datetime as D, html, json, re, sys, urllib.request
from concurrent.futures import ThreadPoolExecutor

U = {'cur': 'https://minfin.com.ua/ua/currency/',
     'fuel': 'https://index.minfin.com.ua/ua/markets/fuel/',
     'tm': 'https://index.minfin.com.ua/ua/markets/fuel/tm/',
     'infl': 'https://index.minfin.com.ua/ua/economy/index/inflation/',
     'pl': 'https://www.tankoapp.com/ceny-paliw/',
     'cap': 'https://benzynamapa.pl/',
     'key': 'https://index.minfin.com.ua/ua/banks/nbu/refinance/'}
today = D.datetime.now(D.timezone(D.timedelta(hours=2))).date()
U['nbu'] = ('https://bank.gov.ua/NBU_Exchange/exchange_site?valcode=usd&sort=exchangedate&order=asc&json'
            f'&start={today - D.timedelta(365):%Y%m%d}&end={today:%Y%m%d}')

# валюти: середні курси, обмінники, міжбанк і курси банків з Мінфіну; історія офіційного курсу з НБУ
CUR = ('usd', 'eur', 'pln', 'gbp', 'chf')
U['cur'] = 'https://minfin.com.ua/ua/currency/'
U['b_usd'] = 'https://minfin.com.ua/ua/currency/banks/usd/'
U['mb'] = 'https://minfin.com.ua/ua/currency/mb/'
for c in CUR:
    U['h_' + c] = (f'https://bank.gov.ua/NBU_Exchange/exchange_site?valcode={c}&sort=exchangedate&order=asc&json'
                   f'&start={today - D.timedelta(1100):%Y%m%d}&end={today:%Y%m%d}')

U['okko'] = 'https://www.okko.ua/fuels'
# ціни пального за областями: адреса сторінки -> назва, яка має стояти в її заголовку
OBL = {'vinnickaya': 'Вінницька', 'volynskaya': 'Волинська', 'dnepropetrovskaya': 'Дніпропетровська', 'zhitomirskaya': 'Житомирська',
       'zakarpatskaya': 'Закарпатська', 'zaporozhskaya': 'Запорізька', 'ivanofrankovskaya': 'Івано-Франківська', 'kievskaya': 'Київська',
       'kirovogradskaya': 'Кіровоградська', 'lvovskaya': 'Львівська', 'nikolaevskaya': 'Миколаївська', 'odesskaya': 'Одеська',
       'poltavskaya': 'Полтавська', 'rovenskaya': 'Рівненська', 'sumskaya': 'Сумська', 'ternopolskaya': 'Тернопільська',
       'harkovskaya': 'Харківська', 'hersonskaya': 'Херсонська', 'hmelnickaya': 'Хмельницька', 'cherkasskaya': 'Черкаська',
       'chernigovskaya': 'Чернігівська', 'chernovickaya': 'Чернівецька'}
for k in OBL:
    U['r_' + k] = f'https://index.minfin.com.ua/ua/markets/fuel/reg/{k}/'

def load(k):
    try:
        q = urllib.request.Request(U[k], headers={'User-Agent': 'Mozilla/5.0'})
        return k, urllib.request.urlopen(q, timeout=30).read().decode('utf-8', 'replace')
    except Exception as e:
        print('не завантажено', k, e, file=sys.stderr)
        return k, ''

def rows(t):
    out = []
    for r in re.findall(r'(?s)<tr[^>]*>(.*?)</tr>', t):
        # зміна за день стоїть окремим тегом <p> усередині комірки курсу
        r = re.sub(r'(?s)<p[^>]*>.*?</p>', '', r)
        out.append([' '.join(html.unescape(re.sub(r'<[^>]+>', '', c)).replace('\xad', '').split())
                    for c in re.findall(r'(?s)<t[dh][^>]*>(.*?)</t[dh]>', r)])
    return out

def n(s):
    m = re.fullmatch(r'-?\d+(?:[.,]\d+)?', s.strip())
    return float(s.replace(',', '.')) if m else None

old = json.load(open(sys.argv[1]))
new, bad, got = json.loads(json.dumps(old)), [], []

def put(path, v, lo, hi, step=.2):
    if v is None:
        return
    ks = path.split('.')
    o = new
    for k in ks[:-1]:
        o = o.setdefault(k, {})
    was = o.get(ks[-1])
    if not lo <= v <= hi or (step and was and abs(v / was - 1) > step):
        bad.append(f'{path}: {was} -> {v}')
        return
    o[ks[-1]] = v
    got.append(path)

with ThreadPoolExecutor(8) as ex:
    P = dict(ex.map(load, U))

i = P['cur'].find('Середній курс в банках')
if i > 0:
    for r in rows(P['cur'][i:P['cur'].find('</table>', i)]):
        if r and r[0] in ('USD', 'EUR', 'PLN') and len(r) >= 4:
            for k, v in zip(('buy', 'sell', 'nbu'), r[1:4]):
                x = n(v)
                put(f'{r[0].lower()}.{k}', x and round(x, 4 if k == 'nbu' else 2), 5 if r[0] == 'PLN' else 20, 150)

KIND = {'Бензин А-95 преміум': 'a95p', 'Бензин А-95': 'a95', 'Бензин А-92': 'a92', 'Дизельне паливо': 'dt', 'Газ автомобільний': 'gas'}
fuel = len(got)
for r in rows(P['fuel']):
    if r and r[0] in KIND:
        put('fuel.avg.' + KIND[r[0]], next((n(c) for c in r[1:] if n(c)), None), 15, 250)
NET = {'ОККО': 'okko', 'WOG': 'wog', 'UKRNAFTA': 'ukrnafta', 'UPG': 'upg', 'SOCAR': 'socar', 'KLO': 'klo', 'БРСМ-Нафта': 'brsm'}
for r in rows(P['tm']):
    if len(r) >= 7 and r[0] in NET:
        for k, v in zip(('a95p', 'a95', 'a92', 'dt', 'gas'), r[2:7]):
            put(f'fuel.st.{NET[r[0]]}.{k}', n(v), 15, 250)
fuel = len(got) > fuel
ua = [dict(n=r[0], **{k: n(v) for k, v in zip(('a95p', 'a95', 'a92', 'dt', 'gas'), r[2:7]) if n(v) and 15 <= n(v) <= 250})
      for r in rows(P['tm']) if len(r) >= 7 and n(r[3])]
if len(ua) > 5:
    new['fuel']['all'] = ua

# ОККО: 100 Pulls і ДП Pulls є лише на сайті мережі. Сторінка зберігає дані як виклик функції: назви змінних окремо, значення окремо
def okko(t):
    m = re.search(r'__NUXT__=\(function\(([^)]*)\)\{', t)
    if not m:
        return {}
    b = t[m.end():t.find('</script>', m.end())]
    vals = re.findall(r'"(?:[^"\\]|\\.)*"|[^,]+', re.sub(r'\)\)?;?\s*$', '', b[b.rfind('}(') + 2:]))
    names = m[1].split(',')
    if len(names) != len(vals):
        return {}
    d, out = dict(zip(names, vals)), {}
    for o in re.findall(r'\{__id:[^{}]*?fuel_code:[^{}]*\}', b):
        v = {k: d.get(x, x).strip('"') for k, x in re.findall(r'(\w+):("(?:[^"\\]|\\.)*"|[^,}]+)', o)}
        out[v.get('fuel_code')] = n(v.get('price', ''))
    return out
ok, ref = okko(P['okko']), new['fuel']['st'].get('okko', {})
# звіряємо звичайні види з Мінфіном: якщо вони розійшлися, сторінка змінилася й преміальним цінам теж не віримо
if all(ok.get(c) and ref.get(k) and abs(ok[c] / ref[k] - 1) < .1 for c, k in (('A-95', 'a95'), ('DP', 'dt'))):
    for c, k in (('Pulls 100', 'a100'), ('Pulls Diesel', 'dtp')):
        was = len(got)
        put(f'fuel.st.okko.{k}', ok.get(c), 15, 250)
        if len(got) > was:
            new['fuel']['okAt'] = today.isoformat()
else:
    bad.append(f'ціни з сайту ОККО: {ok or "немає"}')
FU = ('a95p', 'a95', 'a92', 'dt', 'gas')
for k, name in OBL.items():
    t = P['r_' + k]
    h = re.search(r'(?s)<h1.*?</h1>', t)
    # сайт інколи віддає за всіма адресами ту саму сторінку, тому звіряємо назву області
    if not h or name not in html.unescape(re.sub(r'<[^>]+>', ' ', h[0])).replace('\xad', ''):
        bad.append('область ' + k)
        continue
    avg, st = {}, []
    for r in rows(t):
        if r and r[0] in KIND and len(r) > 1 and n(r[1]) and 15 <= n(r[1]) <= 250:
            avg[KIND[r[0]]] = n(r[1])
        elif len(r) >= 7 and r[0]:
            v = {q: n(x) for q, x in zip(FU, r[2:7]) if n(x) and avg.get(q) and abs(n(x) / avg[q] - 1) < .35}
            if v:
                st.append({'n': r[0], **({'s': NET[r[0]]} if r[0] in NET else {}), **v})
    if avg.get('a95') and avg.get('dt') and st:
        new['fuel'].setdefault('reg', {})[k] = {'n': name, 'at': today.isoformat(), 'avg': avg, 'st': st}
        got.append('reg.' + k)
    else:
        bad.append('область ' + k)

# Польща: медіани цін за мережами та воєводствами, злотих за літр
PK = {'e10': 'a95', 'pb98': 'a98', 'diesel': 'dt', 'lpg': 'gas'}
def links(title):
    i = P['pl'].find(title + '</h2>')
    out = []
    for li in re.findall(r'(?s)<li>(.*?)</li>', P['pl'][i:P['pl'].find('<h2', i)]) if i > 0 else []:
        m, name = re.search(r'data-md="([^"]*)"', li), re.search(r'class="t">([^<]+)', li)
        c = re.search(r'(\d+)\s*stacj', re.sub(r'<[^>]+>', '', li))
        if not (m and name):
            continue
        v = {PK[k]: round(float(x), 2) for k, x in re.findall(r'(\w+):([\d.]+)', m[1]) if k in PK and 1.5 < float(x) < 20}
        if v.get('a95') or v.get('dt'):
            out.append(dict(n=html.unescape(name[1]).strip(), c=int(c[1]) if c else 0, **v))
    return out
pl = {}
for r in rows(P['pl']):
    if r and r[0] == 'Polska' and len(r) >= 5:
        for k, c in zip(('a95', 'dt', 'gas', 'a98'), r[1:5]):
            m = re.match(r'(\d{1,2},\d\d)', c)
            if m and 1.5 < n(m[1]) < 20:
                pl[k] = n(m[1])
if pl.get('a95') and pl.get('dt'):
    new['pl'] = {'at': today.isoformat(), 'avg': pl, 'st': links('Ceny paliw według sieci') or old.get('pl', {}).get('st', []),
                 'reg': links('Ceny paliw według województw') or old.get('pl', {}).get('reg', [])}
    got.append('pl')
if new.get('pl'):
    # граничні ціни діють не завжди: без свіжого запису не показуємо
    i, cap = P['cap'].find('Maksymalne ceny paliw (pakiet'), None
    for r in rows(P['cap'][i:P['cap'].find('</table>', i)]) if i > 0 else []:
        m = re.match(r'Dziś\s*(\d+)', r[0]) if len(r) >= 4 else None
        v = [n(c.replace('zł', '')) for c in r[1:4]] if m else []
        if m and int(m[1]) == today.day and all(v):
            cap = dict(zip(('a95', 'a98', 'dt'), v), d=today.isoformat())
    new['pl']['cap'] = cap

# річна інфляція: добуток індексів за останні 12 місяців
ix = []
for r in rows(P['infl']):
    if r and re.fullmatch(r'20\d\d', r[0]) and len(r) >= 14 and int(r[0]) >= today.year - 2 and not any(a[0] == r[0] for a in ix):
        ix += [(r[0], n(c)) for c in r[1:13] if n(c)]
if len(ix) >= 12:
    p = 1
    for _, v in ix[-12:]:
        p *= v / 100
    put('infl', round((p - 1) * 100, 1), -5, 60, None)
for r in rows(P['key']):
    if len(r) >= 2 and re.match(r'з \d\d\.\d\d\.\d{4}', r[0]):
        put('key', n(r[1]), 0, 60, None)
        break

# ---------- валюти ----------
def table(t, head):
    """рядки валют з першої таблиці після заголовка"""
    i = t.find(head)
    i = t.find('<table', i) if i >= 0 else -1
    return [[re.sub(r'(?<=\d)[^\d,. ].*', '', x) for x in r] for r in rows(t[i:t.find('</table>', i)])] if i >= 0 else []

LIM = {'usd': (30, 120), 'eur': (30, 140), 'pln': (6, 35), 'gbp': (35, 170), 'chf': (30, 170)}
fx = new.setdefault('fx', {})
for c in CUR:
    lo, hi = LIM[c]
    for r in rows(P['cur']):
        if r and r[0] == c.upper() and len(r) >= 4 and all(n(x) for x in r[1:4]):
            for k, v in zip(('buy', 'sell', 'nbu'), r[1:4]):
                put(f'fx.{c}.{k}', round(n(v), 4 if k == 'nbu' else 2), lo, hi)
            break
    for key, page, head in (('ex', 'cur', 'обмінних пунктах'), ('mb', 'mb', '<table')):
        for r in table(P[page], head):
            if r and r[0] == c.upper() and len(r) >= 3 and n(r[1]) and n(r[2]) and n(r[1]) <= n(r[2]):
                put(f'fx.{c}.{key}.buy', round(n(r[1]), 2), lo, hi)
                put(f'fx.{c}.{key}.sell', round(n(r[2]), 2), lo, hi)
                break

# курси окремих банків: загальна таблиця Мінфіну віддає лише долар, тому читаємо сторінку кожного банку
m = re.search(r'"banksExchrates":(\[.*?\}\])', P['b_usd'])
names = [(b['slug'], b['name']) for b in json.loads(m.group(1))][:26] if m else []
U.update({'co_' + s: f'https://minfin.com.ua/ua/company/{s}/currency/' for s, _ in names})
with ThreadPoolExecutor(6) as ex:
    P.update(ex.map(load, ['co_' + s for s, _ in names]))
bk = {c: [] for c in CUR}
for s, name in names:
    t = P['co_' + s]
    # спершу йдуть таблиці готівки, після заголовка «Карткові курси» таблиці картки
    parts, kind = re.split(r'(?=<table)', t), 'c'
    seen = {}
    for a, b in zip(parts, parts[1:]):
        h = re.sub(r'<[^>]+>', ' ', a.split('</table>')[-1]).lower()
        if 'карткові' in h[-200:]:
            kind = 'k'
        for r in rows(b.split('</table>')[0]):
            if len(r) < 4 or r[0].lower() not in CUR:
                continue
            c, v, d = r[0].lower(), [n(x.split()[0]) if x else None for x in r[1:3]], r[3].split('.')
            mid = fx.get(c, {}).get('nbu')
            fresh = len(d) == 3 and (today - D.date(int(d[2]), int(d[1]), int(d[0]))).days <= 6
            if mid and fresh and all(v) and v[0] <= v[1] and all(abs(x / mid - 1) < .15 for x in v):
                seen.setdefault(c, {}).setdefault(kind, [round(x, 4) for x in v])
    for c, v in seen.items():
        bk[c].append({'n': name[:40], **v})
for c in CUR:
    if len(bk[c]) >= 3:
        fx[c].update(bk=bk[c], at=today.isoformat())
        got.append(f'fx.{c}.bk')

# історія: останній рік по робочих днях, давніше раз на тиждень
hs = {}
for c in CUR:
    try:
        hs[c] = {'-'.join(reversed(x['exchangedate'].split('.'))): round(x['rate'] / (x.get('units') or 1), 4) for x in json.loads(P['h_' + c])}
    except Exception as e:
        print('історію не отримано', c, e, file=sys.stderr)
if len(hs) == len(CUR) and all(len(h) > 900 for h in hs.values()):
    year = today - D.timedelta(370)
    ds = [d for d in sorted(set.intersection(*(set(h) for h in hs.values())))
          if (lambda x: x.weekday() < 5 if x >= year else x.weekday() == 4)(D.date.fromisoformat(d))]
    new['fxh'] = {'d': ds, **{c: [hs[c][d] for d in ds] for c in CUR}}

if not got:
    sys.exit('Жодного показника не отримано')
day = today.isoformat()
new['at'] = day
if any(g.startswith('usd') for g in got) and fuel:
    new['ts'] = D.datetime.now(D.timezone.utc).isoformat(timespec='seconds')
if fuel:
    new['fuelAt'] = day
hist = {h['d']: h for h in new.get('hist', [])}
try:
    for x in json.loads(P['nbu'])[::7]:
        d = '-'.join(reversed(x['exchangedate'].split('.')))
        hist.setdefault(d, {'d': d})['n'] = round(x['rate_per_unit'] if 'rate_per_unit' in x else x['rate'], 4)
except Exception as e:
    print('історію курсу не отримано', e, file=sys.stderr)
hist.setdefault(day, {'d': day}).update(usd=new['usd']['buy'], eur=new['eur'].get('buy'), n=new['usd'].get('nbu'),
                                      a95=new['fuel']['avg'].get('a95'), dt=new['fuel']['avg'].get('dt'))
new['hist'] = [hist[d] for d in sorted(hist)][-400:]
json.dump(new, open(sys.argv[2], 'w'), ensure_ascii=False)
print(f'Отримано {len(got)}, відхилено {bad}')
print(json.dumps({k: v for k, v in new.items() if k != 'hist'}, ensure_ascii=False), len(new['hist']))
