"""Local, fictional sample data. No crawler, model provider or notification is invoked."""

import secrets
from datetime import timedelta

from sqlalchemy import select

from . import db
from .models import Article, Dependency, Event, Project, Relation, User
from .pipeline.fetchers import url_hash
from .pipeline.matcher import evaluate, event_text
from .services.auth import create_user


def seed_demo():
    db.init_db()
    with db.SessionLocal() as session:
        project = session.scalar(select(Project).where(Project.code == "DEMO-01"))
        if project is None:
            project = Project(code="DEMO-01", name="沿海冷链出口项目（演示）", country="KEN", industry="agriculture",
                              status="operating", data_status="prototype_demo", location="东港物流区（虚构）",
                              dependencies=[Dependency(kind="route", name="东港集装箱码头", aliases=["东港码头"], mechanism="port")])
            session.add(project)
        event = session.scalar(select(Event).where(Event.title == "东港码头临时暂停装卸（演示）",
                                                   Event.data_status == "prototype_demo"))
        if event is None:
            day = db.utcnow().date() - timedelta(days=1)
            event = Event(title="东港码头临时暂停装卸（演示）", summary="演示公告：东港码头设备检修，暂停装卸 48 小时。",
                          kind="risk", severity="medium", country="KEN", countries=["KEN"], industry="infrastructure",
                          locations=["东港码头"], mechanisms=["port"], risk_tags=["supply_chain"], event_date=day,
                          last_development_at=day, data_status="prototype_demo", review_status="confirmed",
                          labels_locked=True, source_count=1, article_count=1)
            url = "https://example.invalid/guard-demo/port-notice"
            article = session.scalar(select(Article).where(Article.url_hash == url_hash(url)))
            event.articles.append(article or Article(url=url, url_hash=url_hash(url), domain="example.invalid",
                                                      title="虚构演示公告：东港码头检修", summary=event.summary, relevant=True))
            session.add(event)
            session.flush()
            match = evaluate(event, project, event_text(event))
            if match:
                session.add(Relation(project_id=project.id, event_id=event.id, **match))
        login = None
        if not session.scalar(select(User.id).limit(1)):
            password = secrets.token_urlsafe(16)
            create_user(session, "demo", password, role="admin", display_name="演示分析师")
            login = ("demo", password)
        session.commit()
        return project.id, event.id if event else None, login
