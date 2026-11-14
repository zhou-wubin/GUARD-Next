"""人工核验：唯一能产生「已核实直接影响」的入口（R2 / R3）。"""

from sqlalchemy.orm import Session

from ..db import utcnow
from ..models import Alert, Relation
from ..pipeline.alerts import alert_for_relation, push
from ..rules import upgrade_blockers


class UpgradeBlocked(ValueError):
    def __init__(self, missing: list[str]):
        super().__init__("；".join(missing))
        self.missing = missing


def verify(session: Session, rel: Relation, evidence: list[dict], disruption: dict | None,
           reviewer: str = "", note: str = "") -> Alert | None:
    if missing := upgrade_blockers(evidence, disruption):
        raise UpgradeBlocked(missing)
    now = utcnow()
    rel.tier = "direct_verified"
    rel.relation_evidence, rel.disruption_evidence = evidence, disruption
    rel.reviewer, rel.note = reviewer, note
    rel.reviewed_at = rel.updated_at = now
    session.flush()
    alert = alert_for_relation(session, rel)
    if alert is not None:
        push(alert, session)
    return alert
