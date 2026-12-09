"""Run the agent evaluation with the real models (costs money, a few US cents per run).

    uv run python -m ai_service.eval.agent_eval --split dev [--limit 5] [--no-judge]

Needs `docker compose up -d`, a migrated dev database, OPENAI_API_KEY (or LLM_PROVIDER=gemini) and
GEMINI_API_KEY. Core is the fake; the search index is rebuilt from the fixtures. The report goes
to docs/eval/, the full observations next to it as JSON.
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from datetime import date
from pathlib import Path

from langchain_openai import ChatOpenAI
from langgraph.checkpoint.postgres.aio import AsyncPostgresSaver

from ai_service.agent.prompt_builder import PromptBuilder
from ai_service.composition import create_cost_recorder, create_embedder, create_llm_provider
from ai_service.core.checkpoint import create_checkpoint_pool
from ai_service.core.config import Settings
from ai_service.core.db import create_engine, create_sessionmaker
from ai_service.core.redis import create_redis
from ai_service.core.uow import SqlAlchemyUnitOfWork
from ai_service.domain.roles import Role
from ai_service.eval.agent_eval import report
from ai_service.eval.agent_eval.cases import Case, coverage_gaps, load_cases, problems
from ai_service.eval.agent_eval.harness import CaseRunner, Environment
from ai_service.eval.agent_eval.judge import Judge
from ai_service.eval.agent_eval.scoring import check, metrics, needs_judge
from ai_service.eval.fake_core_api import FakeCoreApiClient
from ai_service.services.search_index import SearchIndexService

SERVICE_DIR = Path(__file__).resolve().parents[4]
CASES = SERVICE_DIR / "tests" / "eval" / "cases.jsonl"
OUT_DIR = SERVICE_DIR.parent / "docs" / "eval"
JUDGE_MODEL = "gpt-4o-mini"  # not the agent's model (B7 7-6); accepts temperature 0


def parse_args(argv: list[str] | None = None) -> argparse.Namespace:
    parser = argparse.ArgumentParser(prog="agent_eval", description=__doc__)
    parser.add_argument("--split", choices=("dev", "test", "all"), default="dev")
    parser.add_argument("--limit", type=int, help="run only the first N cases")
    parser.add_argument("--only", help="run only cases whose id contains this text")
    parser.add_argument("--no-judge", action="store_true")
    parser.add_argument("--cases", type=Path, default=CASES)
    parser.add_argument("--out", type=Path, default=OUT_DIR)
    parser.add_argument("--name", help="report file name, without extension")
    return parser.parse_args(argv)


def select(cases: list[Case], args: argparse.Namespace) -> list[Case]:
    chosen = [c for c in cases if args.split in ("all", c.split)]
    if args.only:
        chosen = [c for c in chosen if args.only in c.id]
    return chosen[: args.limit]


async def run(args: argparse.Namespace) -> int:
    settings = Settings()
    cases = load_cases(args.cases)
    fake = FakeCoreApiClient()
    users = {u["key"]: Role(u["role"]) for u in fake.store.users.values()}
    if found := problems(cases, users, set(fake.store.slugs)):
        print("\n".join(found), file=sys.stderr)
        return 2
    embedder = create_embedder(settings)
    if embedder is None:
        print("GEMINI_API_KEY is empty", file=sys.stderr)
        return 2
    engine = create_engine(settings)
    sessionmaker = create_sessionmaker(engine)
    redis = create_redis(settings)
    pool = create_checkpoint_pool(settings.database_url)
    llm = create_llm_provider(settings)

    def uow_factory() -> SqlAlchemyUnitOfWork:
        return SqlAlchemyUnitOfWork(sessionmaker)

    try:
        await pool.open()
        checkpointer = AsyncPostgresSaver(pool)
        await checkpointer.setup()
        costs = create_cost_recorder(settings, uow_factory)
        search = SearchIndexService(fake, embedder, uow_factory, settings.embedding_dimensions)
        await search.reindex_all()
        env = Environment(llm, search, uow_factory, redis, checkpointer, costs)
        judge = None
        if not args.no_judge:
            judge = Judge(
                ChatOpenAI(model=JUDGE_MODEL, temperature=0, api_key=settings.openai_api_key)
            )
        results = await _run_cases(CaseRunner(env), judge, select(cases, args))
    finally:
        await llm.aclose()
        await embedder.aclose()
        await pool.close()
        await redis.aclose()
        await engine.dispose()
    _write(args, settings, cases, results)
    return 0 if all(m.passed is not False for m in metrics(results)) else 1


async def _run_cases(runner: CaseRunner, judge: Judge | None, cases: list[Case]) -> list:
    results = []
    for number, case in enumerate(cases, start=1):
        seen = await runner.run(case)
        if judge is not None and needs_judge(seen):  # blocked turns are not judged
            seen.judge = await judge.grade(case, seen)
        checks = check(case, seen)
        failed = [name for name, ok in checks.items() if not ok]
        print(f"[{number}/{len(cases)}] {case.id} {failed or 'ok'}", flush=True)
        results.append((case, seen, checks))
    return results


def _write(args: argparse.Namespace, settings: Settings, all_cases: list[Case], results) -> None:
    prompts = PromptBuilder()
    provider = settings.llm_provider
    model = settings.openai_chat_model if provider == "openai" else settings.gemini_chat_model
    meta = {
        "date": date.today().isoformat(),
        "split": args.split,
        "agent model": f"{provider}:{model}",
        "judge model": "none" if args.no_judge else JUDGE_MODEL,
        "prompt versions": ", ".join(f"{r.value}={prompts.version(r)}" for r in Role),
        "cases run": len(results),
        "coverage gaps": "; ".join(coverage_gaps(all_cases)) or "none",
    }
    args.out.mkdir(parents=True, exist_ok=True)
    name = args.name or f"{meta['date']}-agent-eval-{args.split}"
    (args.out / f"{name}.md").write_text(
        report.markdown(meta, metrics(results), results), encoding="utf-8"
    )
    data = args.out / "data"
    data.mkdir(exist_ok=True)
    (data / f"{name}.json").write_text(report.dump(meta, results), encoding="utf-8")
    print(f"Report: {args.out / f'{name}.md'}")


def main(argv: list[str] | None = None) -> int:
    loop_factory = asyncio.SelectorEventLoop if sys.platform == "win32" else None
    return asyncio.run(run(parse_args(argv)), loop_factory=loop_factory)


if __name__ == "__main__":
    sys.exit(main())
