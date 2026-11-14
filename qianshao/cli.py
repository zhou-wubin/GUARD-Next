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
    cmp_.add_argument("--provider", choices=["claude", "deepseek"], help="默认取 QS_LLM_PROVIDER")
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
            except Exception:
                if args.once:
                    raise
                logging.exception("后台采集失败，下个周期重试")
            if args.once:
                break
            time.sleep(interval * 60)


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
