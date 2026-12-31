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
