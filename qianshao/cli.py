import argparse
import logging
import os
import time

from .config import get_settings


def main() -> None:
    parser = argparse.ArgumentParser(prog="qianshao", description="GUARD 商业情报与智能平台：非洲项目风险与机会决策")
    sub = parser.add_subparsers(dest="cmd", required=True)
    serve = sub.add_parser("serve", help="启动网页与 API")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    serve.add_argument("--reload", action="store_true")
    worker = sub.add_parser("worker", help="常驻进程：按间隔运行流水线")
    worker.add_argument("--kind", choices=["newsdata"], help="只采集指定类型信源")
    worker.add_argument("--once", action="store_true", help="只检查一次到期信源")
    once = sub.add_parser("run-once", help="立即运行一次流水线")
    once.add_argument("--source", type=int, action="append", help="只跑指定信源 id，可重复")
    sub.add_parser("init-db", help="建表")
    sub.add_parser("seed-knowledge", help="导入已核对的 Guard Ask 官方资料摘要")
    ki = sub.add_parser("knowledge-ingest", help="把 PDF / HTML 资料切段导入知识库（同一份文件重复导入会跳过）")
    ki.add_argument("sources", nargs="*", help="本地文件或 http(s) 地址")
    ki.add_argument("--manifest", help="批量清单 JSON：source / country / kind / title / authority / url / version / published_on / language")
    ki.add_argument("--country", help="ISO3，如 KEN")
    ki.add_argument("--kind", default="guide", choices=["guide", "tax_guide", "statute", "gazette", "other"])
    ki.add_argument("--title", default="")
    ki.add_argument("--authority", default="")
    ki.add_argument("--url", default="")
    ki.add_argument("--version", default="")
    ki.add_argument("--published", help="发布日期 YYYY-MM-DD")
    ki.add_argument("--language", default="zh")
    ki.add_argument("--dry-run", action="store_true", help="只解析、看切了多少段，不写库")
    kr = sub.add_parser("knowledge-reclassify", help="按当前分类规则重算已有段落的主题（不重新下载）")
    kr.add_argument("--dry-run", action="store_true", help="只统计会改动多少段，不写库")
    kl = sub.add_parser("knowledge-lawcodex", help="从 LawCodex 法规库取劳动法 / 海关法原文入库")
    kl.add_argument("--countries", required=True, help="逗号分隔的 ISO3，如 ZMB,TZA,GHA")
    kl.add_argument("--topics", default="labor,customs")
    kl.add_argument("--limit", type=int, default=3, help="每个主题取几份（优先非修订案、较新的）")
    kl.add_argument("--dry-run", action="store_true")
    ke = sub.add_parser("knowledge-eval", help="用一组中文问题评测检索命中率（含旧版基线对照）")
    ke.add_argument("--file", default="qianshao/data/knowledge_eval.json")
    ke.add_argument("--limit", type=int, default=3)
    ke.add_argument("--provider", choices=["off", "local", "api"], help="覆盖当前向量配置，用来对比模式")
    kem = sub.add_parser("knowledge-embed", help="给知识库段落生成向量（local 本机模型 / api 兼容接口）")
    kem.add_argument("--provider", choices=["local", "api"])
    kem.add_argument("--model", default="")
    kem.add_argument("--limit", type=int, default=0, help="只处理前 N 段，0 表示全部")
    kem.add_argument("--batch", type=int, default=64)
    krev = sub.add_parser("knowledge-review", help="知识库复审：列出到期资料或记录一次复核")
    krev.add_argument("--list", action="store_true", help="列出复审状态（默认行为）")
    krev.add_argument("--document", type=int, help="资料 ID")
    krev.add_argument("--next", help="下次复核日期 YYYY-MM-DD")
    krev.add_argument("--note", default="")
    krev.add_argument("--interval", type=int, help="覆盖复审间隔天数（只影响本次列出）")
    kc = sub.add_parser("knowledge-coverage", help="按 12 个重点国列出知识库覆盖矩阵")
    kc.add_argument("--json", action="store_true", help="输出 JSON，便于脚本处理")
    seed = sub.add_parser("seed", help="导入默认信源、核验样例和演示项目")
    seed.add_argument("--no-demo", action="store_true", help="只导入信源，不导入样例事件和演示项目")
    demo = sub.add_parser("next-demo", help="写入虚构的研判样例；空库时创建随机密码的演示管理员")
    demo.add_argument("--login-file", help="把一次性生成的初始演示密码保存到本机文件")
    cu = sub.add_parser("create-user", help="创建账号（第一个管理员也可以用它建）")
    cu.add_argument("username")
    cu.add_argument("--role", default="viewer", choices=["admin", "operator", "analyst", "viewer"])
    cu.add_argument("--name", default="", help="显示名")
    sp = sub.add_parser("set-password", help="重置某个账号的密码")
    sp.add_argument("username")
    cmp_ = sub.add_parser("label-compare", help="抽样对比规则打标与大模型打标（只读，会产生 API 费用）")
    cmp_.add_argument("--limit", type=int, default=20)
    cmp_.add_argument("--dry-run", action="store_true", help="只抽样、只跑规则，不调用大模型")
    cmp_.add_argument("--provider", choices=["claude", "deepseek", "qwen"], help="默认取 QS_LLM_PROVIDER")
    rel = sub.add_parser("relabel", help="用当前规则 / 大模型重标已入库文章并重建事件（人工核验过的不动）")
    rel.add_argument("--dry-run", action="store_true", help="只统计要处理多少篇、预计费用，不改库")
    rel.add_argument("--no-llm", action="store_true", help="不调用大模型（已有大模型标签照旧保留），零成本重建事件与关系")
    rel.add_argument("--force-llm", action="store_true", help="已有大模型标签的文章也重新调用（改了提示词时用）")
    opp = sub.add_parser("refresh-opportunities", help="给已有机会信号补发起方、金额、截止日期、阶段（只调用机会类文章，不重建事件）")
    opp.add_argument("--dry-run", action="store_true", help="只统计要处理多少篇、预计费用，不改库")
    args = parser.parse_args()

    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    logging.getLogger("httpx").setLevel(logging.WARNING)  # 每个请求一行太吵，只保留警告

    if args.cmd == "serve":
        import uvicorn

        uvicorn.run("qianshao.api.app:create_app", factory=True, host=args.host, port=args.port, reload=args.reload)
    elif args.cmd == "init-db":
        from .db import init_db

        init_db()
        print("数据表已就绪")
    elif args.cmd == "seed":
        from .seed import seed

        print(seed(demo=not args.no_demo))
    elif args.cmd == "seed-knowledge":
        from .seed_knowledge import seed

        print(f"已导入 {seed()} 条 Guard Ask 资料")
    elif args.cmd == "knowledge-ingest":
        _knowledge_ingest(args)
    elif args.cmd == "knowledge-review":
        _knowledge_review(args)
    elif args.cmd == "knowledge-coverage":
        _knowledge_coverage(as_json=args.json)
    elif args.cmd == "knowledge-eval":
        _knowledge_eval(args.file, args.limit, args.provider)
    elif args.cmd == "knowledge-embed":
        _knowledge_embed(args)
    elif args.cmd == "knowledge-reclassify":
        _knowledge_reclassify(dry_run=args.dry_run)
    elif args.cmd == "knowledge-lawcodex":
        _knowledge_lawcodex(args)
    elif args.cmd == "next-demo":
        from .next_demo import seed_demo

        project, event, login = seed_demo()
        print(f"演示项目 #{project}，事件 #{event}（虚构，不向外推送）")
        if login:
            if args.login_file:
                fd = os.open(args.login_file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
                with os.fdopen(fd, "w", encoding="utf-8") as file:
                    file.write(f"本地演示账号：{login[0]}\n初始密码：{login[1]}\n")
                print(f"初始演示账号和密码已保存至 {args.login_file}")
            else:
                print(f"本地演示账号：{login[0]}；初始密码：{login[1]}")
    elif args.cmd == "run-once":
        _run_once(args.source)
    elif args.cmd in ("create-user", "set-password"):
        _account(args)
    elif args.cmd == "relabel":
        from .services.relabel import relabel

        result = relabel(dry_run=args.dry_run, use_llm=not args.no_llm, force_llm=args.force_llm)
        print(f"{'预览' if args.dry_run else '完成'}：文章 {result['articles']} 篇 · 大模型调用 "
              f"{result.get('llm_calls', result['llm_calls_planned'])} 次（复用已有大模型标签 {result['llm_reused']} 篇）· 重建事件 {result['events_rebuilt']} 个"
              f" · 保留人工核验 / 样例事件 {result['events_protected']} 个 · 预计费用约 ${result['estimated_cost_usd']}")
        if not args.dry_run:
            print(f"相关文章 {result['relevant']} · 新事件 {result['events']} · 新关系 {result['new_relations']}"
                  f" · 新提醒 {result['alerts']} · 大模型失败 {result['llm_failed']} 次 · token {result['usage']}")
    elif args.cmd == "refresh-opportunities":
        from .services.opportunities import refresh

        r = refresh(dry_run=args.dry_run)
        print(f"{'预览' if args.dry_run else '完成'}：机会事件 {r['events']} 个 · 文章 {r['articles']} 篇 · 预计费用约 ${r['estimated_cost_usd']}")
        if not args.dry_run:
            print(f"大模型调用 {r['llm_calls']} 次（失败 {r['llm_failed']}）· 补到要素 {r['with_details']} 篇 · 机会类型调整 {r['type_changed']} 个事件")
            for x in r["not_opportunity"]:
                print(f"  这次判为非机会，请人工复核：事件 {x['event_id']} · {x['title']}")
    elif args.cmd == "label-compare":
        _label_compare(args.limit, args.dry_run, args.provider)
    elif args.cmd == "worker":
        from . import db
        from .seed import seed_newsdata_sources

        settings = get_settings()
        db.init_db()
        if args.kind == "newsdata":
            if not settings.newsdata_api_key.get_secret_value():
                raise SystemExit("请设置 QS_NEWSDATA_API_KEY")
            with db.SessionLocal.begin() as session:
                added = seed_newsdata_sources(session)
            logging.info("已新增 %d 条 NewsData.io 信源", added)
        interval = min(settings.worker_interval_min, 5) if args.kind == "newsdata" else settings.worker_interval_min
        logging.info("worker 启动，每 %d 分钟检查一次到期信源", interval)
        while True:
            try:
                _run_once(None, trigger="schedule", source_kind=args.kind)
                if not args.kind:
                    from .services.editorial import refresh_sources
                    refresh_sources()
                    try:
                        from .catalog_pipeline import sync_worker
                        sync_worker(db.engine)
                    except Exception as exc:
                        logging.error("目录同步失败，等下次重试 (%s)", type(exc).__name__)
            except Exception:
                if args.once:
                    raise
                logging.exception("后台采集失败，下个周期重试")
            if args.once:
                break
            time.sleep(interval * 60)


def _knowledge_ingest(args) -> None:
    from datetime import date as _date
    from pathlib import Path

    from . import db
    from .services import knowledge_ingest

    db.init_db()
    published = _date.fromisoformat(args.published) if args.published else None
    with db.SessionLocal() as session:
        if args.manifest:
            results = knowledge_ingest.ingest_manifest(session, Path(args.manifest), dry_run=args.dry_run)
        else:
            if not args.sources:
                raise SystemExit("请给出文件或地址，或用 --manifest 批量导入")
            if not args.country:
                raise SystemExit("单篇导入需要 --country，例如 --country KEN")
            results = [
                knowledge_ingest.ingest(
                    session, source, country=args.country, kind=args.kind, title=args.title,
                    authority=args.authority, url=args.url, version=args.version, language=args.language,
                    published_on=published, dry_run=args.dry_run,
                ) | {"source": source, "country": args.country}
                for source in args.sources
            ]
            if not args.dry_run:
                session.commit()

    imported = skipped = failed = 0
    for row in results:
        label = f"{row['country']} · {Path(row['source']).name[:60]}"
        if row["status"] == "skipped":
            skipped += 1
            print(f"  跳过  {label}：{row['reason']}（已有 #{row['document_id']}，{row['sections']} 段）")
        elif row["status"] == "dry-run":
            imported += 1
            topics = " / ".join(f"{key} {value}" for key, value in row["topics"].items())
            print(f"  预览  {label}：{row['pages']} 页 · {row['sections']} 段（{topics}）")
        elif row["status"] == "parsed":
            imported += 1
            topics = " / ".join(f"{key} {value}" for key, value in row["topics"].items())
            print(f"  导入  {label}：{row['pages']} 页 · {row['sections']} 段（{topics}）")
        else:
            failed += 1
            print(f"  失败  {label}：{row.get('reason', '')}")
    print(f"\n{'预览' if args.dry_run else '完成'}：新导入 {imported} 份 · 跳过 {skipped} 份 · 失败 {failed} 份")


def _knowledge_reclassify(dry_run: bool = False) -> None:
    from . import db
    from .services.knowledge_ingest import reclassify

    db.init_db()
    with db.SessionLocal() as session:
        result = reclassify(session)
        if not dry_run:
            session.commit()
    print(f"{'预览' if dry_run else '完成'}：改动 {result['changed']} 段")
    print("  之前:", result["before"])
    print("  之后:", result["after"])


def _knowledge_lawcodex(args) -> None:
    from . import db
    from .services import lawcodex

    countries = [code.strip().upper() for code in args.countries.split(",") if code.strip()]
    topics = tuple(topic.strip() for topic in args.topics.split(",") if topic.strip())
    db.init_db()
    with db.SessionLocal() as session:
        rows = []
        for iso in countries:
            rows += lawcodex.import_country(session, iso, topics=topics, limit=args.limit, dry_run=args.dry_run)
    imported = sum(1 for row in rows if row.get("status") == "parsed")
    skipped = sum(1 for row in rows if row.get("status") == "skipped")
    failed = [row for row in rows if row.get("status") not in ("parsed", "skipped")]
    for row in rows:
        mark = {"parsed": "导入", "skipped": "跳过"}.get(row.get("status"), "失败")
        print(f"  {mark}  {row['country']} {row['topic']:8} {row.get('path', '')[:64]}"
              f"{' · ' + str(row.get('sections')) + ' 段' if row.get('sections') else ''}")
    print(f"\n{'预览' if args.dry_run else '完成'}：导入 {imported} 份 · 跳过 {skipped} 份 · 失败 {len(failed)} 份")


def _knowledge_embed(args) -> None:
    import time

    from . import db
    from .services import embeddings
    from .services import settings as config_store

    db.init_db()
    with db.SessionLocal() as session:
        cfg = config_store.get_all(session)
        if args.provider:
            cfg["embedding_provider"] = args.provider
        if args.model:
            cfg["embedding_model"] = args.model
        provider = cfg.get("embedding_provider")
        if provider == "off":
            raise SystemExit("向量检索处于关闭状态，用 --provider local 或 api")
        try:
            embedder = embeddings.get(cfg)
        except embeddings.Unavailable as exc:
            raise SystemExit(str(exc)) from None
        waiting = embeddings.pending(session, embedder.provider, embedder.model)
        print(f"模式 {provider} · 模型 {embedder.model} · 维度 {embedder.dim} · 待处理 {waiting} 段")
        if not waiting:
            print("没有需要处理的段落")
            return
        started = time.perf_counter()
        written = embeddings.build(session, embedder, batch=args.batch, limit=args.limit or None)
        session.commit()
        elapsed = time.perf_counter() - started
        print(f"完成：写入 {written} 段，用时 {elapsed:.1f}s（{written / max(elapsed, 0.01):.0f} 段/秒）")


def _knowledge_review(args) -> None:
    from datetime import date as _date

    from . import db
    from .services import review as review_service
    from .services import settings as config_store

    db.init_db()
    with db.SessionLocal() as session:
        interval = args.interval or int(config_store.get_all(session).get("review_interval_days") or 365)
        if args.document:
            if not args.next:
                raise SystemExit("记录复核要带 --next YYYY-MM-DD")
            row = review_service.record(session, args.document, user="cli",
                                        next_review_at=_date.fromisoformat(args.next), note=args.note)
            session.commit()
            print(f"已记录：资料 #{row.document_id} · 下次复核 {row.next_review_at}")
            return
        data = review_service.rows(session, interval_days=interval)
        summary = review_service.summary(session, interval_days=interval)
        counts = summary["counts"]
        attention = [row for row in data if row["status"] in ("overdue", "due_soon")]
        for row in attention:
            print(f"  {row['status']:<9} {row['country']} {row['due'] or '—':<10} {row['title'][:52]}")
        print(f"\n共 {summary['total']} 份：过期 {counts['overdue']} · 30 天内到期 {counts['due_soon']}"
              f" · 有效 {counts['ok']} · 未安排 {counts['unplanned']}（间隔 {interval} 天）")


def _knowledge_eval(path: str, limit: int, provider: str | None = None) -> None:
    import json
    from pathlib import Path

    from . import db
    from .services.knowledge_eval import evaluate

    cases = json.loads(Path(path).read_text(encoding="utf-8"))
    db.init_db()
    from .services import settings as config_store

    with db.SessionLocal() as session:
        cfg = config_store.get_all(session)
        if provider:
            cfg["embedding_provider"] = provider
        report = evaluate(session, cases, limit=limit, cfg=cfg)
    for row in report["rows"]:
        mark = "✓" if row["new_hit3"] else "✗"
        fact = "" if not row.get("fact") else (" · 事实命中" if row["new_fact"] else " · 事实未命中")
        first = (row["new"][0] if row["new"] else "（无结果）")[:40]
        print(f"{mark} {row['country']} {first}{fact}")
    summary = report["summary"]
    print(f"\n命中率（{summary['cases']} 题）：新 BM25 top1 {summary['new_hit1']:.0%} · top{limit} {summary['new_hit3']:.0%}"
          f" ｜ 旧版 top1 {summary['old_hit1']:.0%} · top{limit} {summary['old_hit3']:.0%}")
    print(f"单题平均耗时：新 {summary['new_ms']:.0f} ms ｜ 旧 {summary['old_ms']:.0f} ms")
    if summary["fact_cases"]:
        print(f"事实级命中（{summary['fact_cases']} 题，答案内容里有没有那条事实）："
              f"新 {summary['new_fact']:.0%} ｜ 旧 {summary['old_fact']:.0%}")


def _knowledge_coverage(as_json: bool = False) -> None:
    import json

    from . import db
    from . import taxonomy as tx
    from .focus import FOCUS_COUNTRIES
    from .services.knowledge_ingest import coverage

    db.init_db()
    with db.SessionLocal() as session:
        data = coverage(session, [(iso, tx.COUNTRY_ZH[iso]) for iso in FOCUS_COUNTRIES])
    if as_json:
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return
    topics = data["topics"]
    header = "国别        " + "".join(f"{name:>12}" for name in ("法律", "税务", "用工", "海关")) + "     文档"
    print(header)
    print("-" * (len(header) + 4))
    filled = 0
    for iso, zh in data["countries"]:
        row = data["cells"][iso]
        cells = []
        for topic in topics:
            cell = row["cells"][topic]
            mark = "" if (cell["sections"] or cell["cards"]) else "·"
            cells.append(f"{cell['sections']:>5}段/{cell['cards']}卡{mark}")
            if cell["sections"] or cell["cards"]:
                filled += 1
        print(f"{zh:<9}{iso} " + "".join(f"{cell:>12}" for cell in cells) + f"{row['documents']:>7}")
    print(f"\n有资料的格子：{filled} / {len(data['countries']) * len(topics)}"
          f"（段 = 从原文切出的可检索片段，卡 = 人工整理的知识条目；· 表示空缺）")


def _run_once(source_ids, trigger: str = "manual", *, source_kind: str | None = None) -> None:
    from . import db
    from .models import FetchRun
    from .pipeline.runner import run_pipeline

    db.init_db()
    run_id = run_pipeline(trigger=trigger, source_ids=source_ids, force=bool(source_ids) or trigger == "manual",
                          source_kind=source_kind)
    if run_id is None:
        if not source_kind:
            print("已有流水线在运行，本次跳过")
        return
    with db.SessionLocal() as session:
        run = session.get(FetchRun, run_id)
        print(f"[{run.status}] 信源 {run.sources} · 抓取 {run.fetched} · 新文章 {run.new_articles} · 相关 {run.relevant}"
              f" · 新事件 {run.new_events} · 更新事件 {run.updated_events} · 新关系 {run.new_relations}"
              f" · 新告警 {run.new_alerts} · 大模型调用 {run.llm_calls}")
        for err in run.errors:
            print(f"  ! {err['source']}：{err['error']}")


def _account(args) -> None:
    import getpass

    from sqlalchemy import func, select

    from . import db
    from .models import User
    from .services import auth

    password = getpass.getpass("密码（至少 8 位）：")
    if password != getpass.getpass("再输一次：") :
        raise SystemExit("两次输入不一致")
    db.init_db()
    with db.SessionLocal() as session:
        try:
            if args.cmd == "create-user":
                user = auth.create_user(session, args.username, password, args.role, args.name)
            else:
                user = session.scalar(select(User).where(func.lower(User.username) == args.username.lower()))
                if user is None:
                    raise ValueError(f"没有账号 {args.username}")
                auth.validate_password(password)
                user.password_hash = auth.hash_password(password)
                auth.revoke_all(session, user.id)
        except ValueError as exc:
            raise SystemExit(str(exc)) from None
        session.commit()
        print(f"已{'创建' if args.cmd == 'create-user' else '重置'}：{user.username}（{auth.ROLES[user.role]}）")


def _label_compare(limit: int, dry_run: bool, provider: str | None) -> None:
    from .services.label_compare import compare

    report = compare(limit, dry_run, provider)
    s = report["stats"]
    print(f"\n抽样 {s['sampled']} 篇 · 模型 {report['model']}{' · 仅规则（dry-run）' if dry_run else ''}")
    for r in report["rows"]:
        rule, llm = r["rule"], r["llm"]
        mark = lambda x: "相关" if x["relevant"] else "—"  # noqa: E731
        line = f"  #{r['id']:<4} 规则[{mark(rule)} {rule['country']} {','.join(rule['tags'])}]"
        if llm:
            line += f"  模型[{mark(llm)} {llm['country']} {','.join(llm['tags'])}] {llm['title_zh']}"
        elif r["error"]:
            line += f"  模型失败：{r['error']}"
        print(line + f"\n         {r['title'][:90]}")
    if not dry_run:
        print(f"\n模型完成 {s['labeled']}/{s['sampled']} · 规则判相关 {s['rule_relevant']} · 模型判相关 {s['llm_relevant']}"
              f" · 去掉噪音 {s['noise_removed']} · 补回漏判 {s['recall_added']} · 主国家改判 {s['country_changed']}")
        u = report["usage"]
        cost = f" · 约 ${report['cost_usd']:.3f}" if report["cost_usd"] is not None else ""
        print(f"token：输入 {u['input']} · 输出 {u['output']} · 写缓存 {u['cache_write']} · 读缓存 {u['cache_read']}{cost}")
    print(f"完整对照：{report['path']}")


if __name__ == "__main__":
    main()
