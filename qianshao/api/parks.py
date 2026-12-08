"""Curated public directory; no client data or unsupported fit scores."""
import json
from functools import lru_cache
from pathlib import Path

from fastapi import APIRouter, HTTPException, Query
from .public import public_link

router = APIRouter(prefix='/api/public/parks', tags=['园区资源'])


@lru_cache(maxsize=1)
def registry():
    return json.loads((Path(__file__).resolve().parents[1] / 'data' / 'parks_public.json').read_text('utf-8'))


def historic(p):
    return p['inventory_tier'] == 'historical_or_boundary_unresolved'


def operator(p):
    value = p.get('operator_group') or ''
    return 'arise' if value.startswith('ARISE') else ('ipdc' if value.startswith('IPDC') else 'unknown')


def summary(p):
    keys = ['id', 'name', 'country_iso2', 'country_zh', 'location_text', 'entity_type', 'inventory_tier',
            'status_summary', 'sector_tags', 'reviewed_at', 'status_conflict']
    return {**{k: p.get(k) for k in keys}, 'operator': operator(p), 'operator_name': p.get('operator_group'),
            'source_count': len(p['source_ids']), 'historical': historic(p)}


@router.get('')
def listing(q: str = Query('', max_length=100), country: str = Query('', max_length=2),
            operator_key: str = Query('', pattern='^(|arise|ipdc|unknown)$'), include_history: bool = False,
            offset: int = Query(0, ge=0), limit: int = Query(12, ge=1, le=24)):
    data = registry()
    words = q.casefold().split()
    rows = [p for p in data['records'] if (include_history or not historic(p))
            and (not country or p['country_iso2'] == country.upper())
            and (not operator_key or operator(p) == operator_key)
            and all(w in ' '.join([p['name'], p['location_text'], p['country_zh'], p.get('operator_group') or '',
                                   ' '.join(p['sector_tags'])]).casefold() for w in words)]
    return {'items': [summary(p) for p in rows[offset:offset+limit]], 'total': len(rows), 'offset': offset,
            'limit': limit, 'snapshot_date': data['snapshot_date'], 'catalog_records': len(data['records']),
            'countries': data['country_coverage'], 'countries_with_records': len({p['country_iso2'] for p in data['records']}),
            'coverage_complete': False}


@router.get('/{park_id}')
def detail(park_id: str):
    data = registry()
    p = next((p for p in data['records'] if p['id'] == park_id), None)
    if not p:
        raise HTTPException(404, '未找到该园区记录')
    sources = []
    for s in data['sources']:
        if s['id'] in p['source_ids'] and (url := public_link(s['url'])):
            sources.append({k: s.get(k) for k in ['id', 'title', 'published_or_period', 'locator']} | {'url': url})
    allowed = {s['id'] for s in sources}
    related = []
    for r in data['entity_relations']:
        other = r['parent_id'] if r['child_id'] == park_id else r['child_id'] if r['parent_id'] == park_id else None
        if other and (item := next((x for x in data['records'] if x['id'] == other), None)):
            related.append({'id': item['id'], 'name': item['name'], 'relation': r['relation']})
    return {**summary(p), 'notes': p['notes'], 'parent_platform': p['parent_platform'],
            'observations': [o for o in p['observations'] if o['source_id'] in allowed], 'sources': sources,
            'related': related, 'commercial_terms': {'rent': None, 'available_area': None, 'utility_tariff': None, 'delivery': None},
            'surroundings': None, 'fit_score': None}
