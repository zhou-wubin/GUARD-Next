"""Public, source-free projection. Original evidence stays in the internal registry.

Areas describe recorded boundaries, never available plots. Conflicting values
within a scope are withheld rather than averaged or selected arbitrarily.
"""
import math
from datetime import date

AREA_LABELS = {'total': '园区范围', 'phase': '分期范围', 'developed': '已开发范围',
               'green': '绿化保留范围', 'functional': '功能区范围', 'parent': '母区共用范围'}
STATUS_LABELS = {'operational_reported': '记录显示运营，交付条件待核',
                 'non_operational': '记录显示未运营', 'construction': '建设／开发中，交付待核',
                 'conflicting': '运营状态存在差异，待核实', 'historical': '历史线索，现状待核',
                 'unverified': '已收录，运营与交付状态待核'}


def scope_code(o):
    scope = str(o.get('scope', '')).casefold()
    if o['field'] == 'shared_parent_area' or '父区' in scope or '父级' in scope:
        return 'parent'
    if 'green' in scope or '绿化' in scope:
        return 'green'
    if 'developed area' in scope:
        return 'developed'
    if '功能区' in scope:
        return 'functional'
    if o['field'] == 'phase_area' or '一期' in scope or 'phase1' in scope:
        return 'phase'
    return 'total'


def positive_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value) and value > 0


def normalized_areas(p):
    groups = {}
    for o in p.get('observations', []):
        if o['field'] not in ('area', 'phase_area', 'shared_parent_area'):
            continue
        code = scope_code(o)
        # A list of phase sizes has no safely inferred phase labels; retain internally.
        if not positive_number(o.get('value')):
            continue
        factor = {'ha': 1, 'acre': 0.40468564224, 'acres': 0.40468564224,
                  'm2': 0.0001, 'km2': 100}.get(o.get('unit'))
        if factor is None:
            continue
        value = round(o['value'] * factor, 4)
        groups.setdefault(code, set()).add(value)
    rows = []
    for code, values in groups.items():
        anomaly = 'newrest-airline' in p['id']
        uncertain = len(values) != 1 or anomaly
        rows.append({'scope': code, 'label': AREA_LABELS[code], 'value_ha': None if uncertain else next(iter(values)),
                     'unit': 'ha', 'quality': 'needs_review' if uncertain else 'recorded',
                     'note': '面积口径待核实' if uncertain else '记录范围，非当前可租售面积'})
    return rows


def standardized(p):
    raw = p.get('status_summary', '')
    tier = p.get('inventory_tier')
    if p.get('status_conflict') or '冲突' in raw:
        status = 'conflicting'
    elif tier == 'historical_or_boundary_unresolved':
        status = 'historical'
    elif '非运营' in raw or 'Un operational' in raw:
        status = 'non_operational'
    elif '列运营' in raw or '已运营' in raw or '：Operational' in raw or '列为运营园区' in raw or '有在营企业' in raw:
        status = 'operational_reported'
    elif tier == 'regulatory_construction' or any(w in raw for w in ['开发中', '开发／建设', '正式启动建设', '规划／开发']):
        status = 'construction'
    else:
        status = 'unverified'
    try:
        reviewed = date.fromisoformat(p.get('reviewed_at', '')).isoformat()
    except (ValueError, TypeError):
        reviewed = None
    return {'schema_version': 1, 'status_code': status, 'status_label': STATUS_LABELS[status],
            'areas': normalized_areas(p), 'reviewed_at': reviewed,
            'verification': '公开资料整理，尚未经现场核验'}
