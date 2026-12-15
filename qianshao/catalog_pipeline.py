"""Internal catalog ingestion. Only public registry fields are projected.
Rules identify source records. They do not certify commercial facts or publish.
"""
import hashlib
import json
import re
from datetime import date
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5
from urllib.parse import urlsplit

from .api.park_standardization import standardized
from .data_engine import DOMAINS, now, uid
from .taxonomy import COUNTRY_ZH, INDUSTRIES

DATA = Path(__file__).parent / 'data'
RULE = 'registry-v1'
MAX_NAME = 300


def canonical(obj):
    return json.dumps(obj, sort_keys=True, ensure_ascii=False, separators=(',', ':'), allow_nan=False)


def digest(payload):
    return hashlib.sha256(payload.encode()).hexdigest()


def key(value):
    return str(uuid5(NAMESPACE_URL, 'urn:guard:catalog:' + value))


def insert(c, table, **values):
    # Identifiers come only from the fixed model mapping below.
    c.execute(f"INSERT INTO de_{table} ({','.join(values)}) VALUES ({','.join('?' for _ in values)})",
              tuple(values.values()))


def snapshot(c, source, data):
    payload = canonical(data)
    sha = digest(payload)
    sid = key('snapshot:' + source + ':' + sha)
    existing = c.execute('SELECT payload FROM de_snapshot_payloads WHERE snapshot_id=?', (sid,)).fetchone()
    if existing:
        if existing[0] != payload:
            raise ValueError('snapshot mismatch')
        return sid, False
    insert(c, 'source_snapshots', id=sid, source_url=source, sha256=sha, fetched_at=now().isoformat(),
           storage_uri='sqlite:de_snapshot_payloads/' + sid, rights_status='internal')
    insert(c, 'snapshot_payloads', snapshot_id=sid, payload=payload)
    return sid, True


def observation(c, eid, sid, field, raw, value, locator, *, identity=False, conflict=False):
    if not locator or raw is None:
        raise ValueError('missing evidence')
    normalized = canonical(value) if value is not None else None
    prior = c.execute("""SELECT CAST(normalized_value AS TEXT) FROM de_field_claims
                         WHERE entity_id=? AND field_name=? AND review_status='accepted'""",
                      (eid, field)).fetchone()
    if prior and json.loads(prior[0]) == value and not conflict:
        return
    if conflict or prior:
        status, reason = 'conflict', '来源存在差异或新值与已核验记录不符'
    elif identity and value is not None:
        status, reason = 'accepted', '既有目录的来源编号及格式已匹配，仅确认记录身份'
    else:
        status, reason = 'pending', '需人工核对原文、口径和适用日期'
    cid, timestamp = key('claim:' + eid + ':' + sid + ':' + field), now().isoformat()
    insert(c, 'field_claims', id=cid, entity_id=eid, snapshot_id=sid, field_name=field,
           original_value=canonical(raw), normalized_value=normalized, locator=locator,
           observed_at=timestamp, review_status=status, reviewer=RULE, reviewed_at=timestamp)
    insert(c, 'review_log', id=uid(), claim_id=cid, actor=RULE, reason=reason,
           result=status, reviewed_at=timestamp)


def register(c, kind, origin, ref, name, record, table, fields, *, title_conflict=False):
    if kind not in DOMAINS or not ref or not name.strip() or not origin:
        raise ValueError('invalid entity identity')
    code = kind.upper() + '-' + (ref if kind in ('country','industry') else key(origin + ':' + ref))
    if len(code) > 64:
        raise ValueError('invalid business code')
    eid = key('entity:' + code)
    source = 'guard://' + origin + '/' + ref
    sid, fresh = snapshot(c, source, record)
    if not fresh:
        return eid, sid, False
    existing = c.execute('SELECT name FROM de_entities WHERE id=?', (eid,)).fetchone()
    if not existing:
        ts = now().isoformat()
        insert(c, 'entities', id=eid, business_code=code, name=name[:MAX_NAME], kind=kind,
               published=0, created_at=ts, updated_at=ts)
        insert(c, table, id=eid, **fields)
    observation(c, eid, sid, 'source_id', ref, ref, origin + '/' + ref, identity=True)
    if not existing or existing[0] != name[:MAX_NAME] or title_conflict:
        observation(c, eid, sid, 'name', name, name, origin + '/' + ref + '/name',
                    identity=kind in ('country','industry'), conflict=bool(existing) or title_conflict)
    return eid, sid, True


def import_registry(c, registry):
    crosswalk = json.loads((DATA / 'legal_catalog.json').read_text())
    iso3 = {x['iso2']: code for code, x in crosswalk.items()}
    countries, industries = {}, {}
    for iso, name in COUNTRY_ZH.items():
        if not re.fullmatch('[A-Z]{3}',iso) or iso3[crosswalk[iso]['iso2']] != iso:
            raise ValueError('invalid ISO crosswalk')
        countries[iso] = register(c, 'country','taxonomy/countries',iso,name,
                                  dict(iso3=iso,name=name),'countries',dict(iso3=iso))[0]
    for code, item in INDUSTRIES.items():
        name = item['zh']
        industries[name] = register(c,'industry','taxonomy/industries',code,name,
            dict(code=code,name=name),'industries',
            dict(taxonomy='guard',taxonomy_version='1',code=code))[0]
    sources = {s['id']: {k:s.get(k) for k in ('id','title','retrieved_at','locator')} for s in registry['sources']}
    seen = set()
    for p in registry['records']:
        ref = p['id']
        if ref in seen or not p['source_ids']:
            raise ValueError('duplicate or unsourced park')
        seen.add(ref)
        iso = iso3[p['country_iso2']]
        country_id = countries[iso]
        # Never infer ownership from historic references or a similar name.
        group = p.get('operator_group')
        operator_id = None
        if group in ('ARISE IIP（昇非）','IPDC') and p['inventory_tier'] != 'historical_or_boundary_unresolved':
            operator_id = register(c,'organization','parks/operators',group,group,
                dict(name=group,first_record=next(x['id'] for x in registry['records'] if x.get('operator_group')==group)),
                'organizations',dict(organization_type='reported_operator'))[0]
        record = {k:p.get(k) for k in ('id','name','country_iso2','entity_type','location_text',
                  'operator_group','reviewed_at','status_conflict','inventory_tier','status_summary','observations','sector_tags')}
        record['sources'] = [sources[s] for s in p['source_ids']]
        info = standardized(p)
        eid, sid, fresh = register(c,'park','parks',ref,p['name'],record,'industrial_parks',
            dict(country_id=country_id,park_type=p['entity_type'],operator_id=operator_id))
        if not fresh:
            continue
        prefix = 'parks_public.json/' + ref + '/'
        old_country = c.execute('SELECT country_id FROM de_industrial_parks WHERE id=?',(eid,)).fetchone()[0]
        observation(c,eid,sid,'country',p['country_iso2'],iso,prefix+'country_iso2',
                    identity=True, conflict=country_id!=old_country)
        observation(c,eid,sid,'status',p.get('status_summary') or '',info['status_code'] if p.get('status_summary') else None,
                    prefix+'status_summary',conflict=info['status_code']=='conflicting')
        for area in info['areas']:
            if area['scope']=='total':
                raw = [o for o in p['observations'] if o['field']=='area']
                observation(c,eid,sid,'area_ha',raw,area['value_ha'],prefix+'observations',
                            conflict=area['quality']!='recorded')
        for tag in p['sector_tags']:
            if tag in industries:
                c.execute("INSERT INTO de_park_industries VALUES (?,?) ON CONFLICT DO NOTHING",(eid,industries[tag]))
    return countries

def import_sources(c, countries):
    rows = c.execute("""SELECT a.id,a.title,a.url,a.labels,s.url,a.summary FROM articles a JOIN sources s ON a.source_id=s.id
                        WHERE s.enabled=1 AND s.public_listing=1 AND s.kind='worldbank'
                        AND a.relevant=1 ORDER BY a.id""")
    skipped = 0
    for aid,title,url,labels,feed,summary in rows:
        try:
            preset = json.loads(labels)['preset']
            country = preset['primary_country']
            stage = preset['opp_stage']
            ref = preset['source_ref']
            if not (title.strip() and country in countries and stage in ('announced','tendering','awarded')
                    and urlsplit(feed).hostname=='search.worldbank.org'
                    and isinstance(ref,str) and ref.startswith('wb:') and 0<len(ref[3:].strip())<=210
                    and not any(ord(ch)<32 for ch in ref)
                    and re.fullmatch(r'https://projects\.worldbank\.org/en/projects-operations/procurement-detail/[A-Za-z0-9_.-]+',url)):
                skipped += 1
                continue
        except (ValueError, TypeError, KeyError, AttributeError):
            skipped += 1
            continue
        deadline = preset.get('opp_deadline')
        # The procurement key matches Radar's jurisdiction + official reference.
        # Retain a digest, never copy the article body or contact details.
        identity = country + ':' + ref[3:].strip()
        record = dict(name=title,reference=ref,stage=stage,country=country,deadline=deadline,url=url,
                      summary_sha256=digest(summary or ''),article_id=aid)
        eid,sid,fresh = register(c,'procurement','worldbank',identity,title,record,'procurements',
                                 dict(source_system='worldbank',reference=identity,country_id=countries[country]))
        if not fresh:
            continue
        try:
            normalized = date.fromisoformat(deadline).isoformat() if deadline else None
        except (TypeError,ValueError):
            normalized = None
        insert(c,'notice_versions',id=uid(),procurement_id=eid,snapshot_id=sid,
               article_id=aid,stage=stage,deadline=normalized,recorded_at=now().isoformat())
        observation(c,eid,sid,'stage',stage,stage,'articles/'+str(aid)+'/preset/opp_stage')
        observation(c,eid,sid,'country',country,country,'articles/'+str(aid)+'/preset/primary_country',identity=True)
        if deadline:
            observation(c,eid,sid,'deadline',deadline,normalized,'articles/'+str(aid)+'/preset/opp_deadline',
                        conflict=normalized is None)
    for slug,kind,title,country,start,end,organizer,revision in c.execute("""
            SELECT slug,kind,title,country,event_start,event_end,organizer,revision FROM editorial_entries
            WHERE status='published' AND visibility='public'
            AND kind IN ('training','conference','exhibition','investment','risk')"""):
        domain = kind if kind in ('investment','risk') else 'academy'
        fields = dict(country_id=countries.get(country))
        if domain=='investment' and not fields['country_id']:
            skipped += 1
            continue
        if domain=='academy':
            fields.update(starts_on=start,ends_on=end,organizer=organizer)
        table = {'academy':'academy_events','investment':'investment_projects','risk':'risk_events'}[domain]
        register(c,domain,'editorial/'+domain,slug,title,dict(name=title,slug=slug,kind=kind,
                 country=country,start=start,end=end,organizer=organizer,revision=revision),table,fields)
    return skipped


def ingest(c, registry=None):
    if registry is None:
        registry = json.loads((DATA/'parks_public.json').read_text())
    countries = import_registry(c,registry)
    return import_sources(c,countries)


def sync_worker(engine):
    if engine.dialect.name != 'sqlite':
        return
    from .catalog_migrate import migrated
    with engine.connect() as conn:
        c = conn.connection.driver_connection
        if not migrated(c):
            return
        conn.exec_driver_sql('BEGIN IMMEDIATE')
        ingest(c)
        conn.commit()
