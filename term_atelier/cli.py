"""CLI entry points (argparse; no extra dependency)."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from .config import default_data_dir, load_config, save_config
from .models import (
    AppConfig,
    BackendSettings,
    Correction,
    LearnRequest,
    PersonaInput,
    TermEntry,
    TranslationRequest,
)
from .orchestrator import create_app_context


def _print_json(value) -> None:
    if hasattr(value, "model_dump"):
        value = value.model_dump(mode="json")
    print(json.dumps(value, ensure_ascii=False, indent=2))


def cmd_serve(args: argparse.Namespace) -> int:
    import uvicorn

    from .web import create_app

    app = create_app(Path(args.data_dir) if args.data_dir else None)
    print(f"Term Atelier: http://{args.host}:{args.port}")
    uvicorn.run(app, host=args.host, port=args.port, log_level="info")
    return 0


def cmd_translate(args: argparse.Namespace) -> int:
    store, orchestrator = create_app_context(
        Path(args.data_dir) if args.data_dir else None
    )
    text = Path(args.file).read_text(encoding="utf-8") if args.file else args.text
    if not text:
        print("请用 --text 或 --file 提供原文", file=sys.stderr)
        return 2
    request = TranslationRequest(
        text=text,
        source_lang=args.source,
        target_lang=args.target,
        brand=args.brand,
        version=args.version,
        project=args.project,
        domain=args.domain,
        persona_id=args.persona,
        show_prompt=args.show_prompt,
    )
    result = orchestrator.translate(request)
    if args.json:
        _print_json(result)
    else:
        print(result.translation)
        print(f"\n[guards={result.guard_status}] backend={result.backend} model={result.model}")
        for note in result.guard_notes:
            print(f"  - {note}")
    return 0


def cmd_teach(args: argparse.Namespace) -> int:
    _, orchestrator = create_app_context(Path(args.data_dir) if args.data_dir else None)
    item = orchestrator.teach(
        source_text=args.source_text,
        bad_translation=args.bad,
        good_translation=args.good,
        brand=args.brand,
        version=args.version,
        project=args.project,
        source_lang=args.source,
        target_lang=args.target,
        domain=args.domain,
        note=args.note,
        approve=args.approve,
    )
    _print_json(item)
    return 0


def cmd_term(args: argparse.Namespace) -> int:
    store, _ = create_app_context(Path(args.data_dir) if args.data_dir else None)
    if args.term_cmd == "add":
        item = store.add_term(
            TermEntry(
                brand=args.brand,
                version=args.version,
                project=args.project,
                source_lang=args.source,
                target_lang=args.target,
                domain=args.domain,
                source_term=args.source_term,
                target_term=args.target_term,
                aliases=args.alias or [],
                note=args.note,
                status="approved" if args.approve else "candidate",
            )
        )
        _print_json(item)
    elif args.term_cmd == "list":
        items = store.list_terms(
            args.brand, args.version, args.source, args.target, args.status, args.query,
            project=args.project,
        )
        _print_json(items)
    elif args.term_cmd == "approve":
        _print_json(store.update_term(args.id, status="approved"))
    elif args.term_cmd == "retire":
        _print_json(store.update_term(args.id, status="retired"))
    elif args.term_cmd == "delete":
        print("deleted" if store.delete_term(args.id) else "not found")
    return 0


def cmd_review(args: argparse.Namespace) -> int:
    store, _ = create_app_context(Path(args.data_dir) if args.data_dir else None)
    terms = store.list_terms(args.brand, args.version, status="candidate", project=args.project)
    corrections = store.list_corrections(
        args.brand, args.version, status="candidate", project=args.project
    )
    _print_json(
        {
            "terms": [item.model_dump(mode="json") for item in terms],
            "corrections": [item.model_dump(mode="json") for item in corrections],
        }
    )
    return 0


def cmd_learn(args: argparse.Namespace) -> int:
    _, orchestrator = create_app_context(Path(args.data_dir) if args.data_dir else None)
    content = Path(args.file).read_text(encoding="utf-8")
    report = orchestrator.learn(
        LearnRequest(
            content=content,
            brand=args.brand,
            version=args.version,
            project=args.project,
            title=args.title or Path(args.file).name,
            kind=args.kind,
            source_lang=args.source,
            target_lang=args.target,
            domain=args.domain,
        )
    )
    _print_json(report)
    return 0


def cmd_persona(args: argparse.Namespace) -> int:
    store, _ = create_app_context(Path(args.data_dir) if args.data_dir else None)
    if args.persona_cmd == "list":
        _print_json([item.model_dump(mode="json") for item in store.list_personas()])
    elif args.persona_cmd == "edit":
        existing = store.get_persona(args.id)
        if existing is None:
            print("人设不存在", file=sys.stderr)
            return 2
        if existing.readonly:
            print("内置人设不可修改；请在 Web 端复制后再编辑", file=sys.stderr)
            return 2
        payload = PersonaInput(
            id=existing.id,
            brand=existing.brand,
            version=existing.version,
            project=existing.project,
            name=args.name or existing.name,
            lang_pair=existing.lang_pair,
            tone=existing.tone,
            system_prompt=args.prompt or existing.system_prompt,
            examples=existing.examples,
        )
        _print_json(store.save_persona(existing.model_copy(update=payload.model_dump(exclude={"id"}))))
    return 0


def cmd_config(args: argparse.Namespace) -> int:
    data_dir = Path(args.data_dir) if args.data_dir else None
    current = load_config(data_dir)
    if args.config_cmd == "show":
        _print_json(current.model_dump(mode="json"))
        return 0
    backend_updates: dict = {}
    if args.backend:
        backend_updates["backend"] = args.backend
    if args.base_url:
        backend_updates["base_url"] = args.base_url
    if args.api_key is not None:
        backend_updates["api_key"] = args.api_key
    if args.model:
        backend_updates["model"] = args.model
    top_updates: dict = {}
    if args.brand:
        top_updates["default_brand"] = args.brand
    if args.version:
        top_updates["default_version"] = args.version
    config = current.model_copy(
        update={
            **top_updates,
            "backend": current.backend.model_copy(update=backend_updates),
        }
    )
    save_config(config, data_dir)
    _print_json(config.model_dump(mode="json"))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="ta", description="Term Atelier 本地翻译工作台")
    parser.add_argument("--data-dir", help="数据目录（默认 <项目>/data）")
    sub = parser.add_subparsers(dest="command", required=True)

    p_serve = sub.add_parser("serve", help="启动 Web 工作台")
    p_serve.add_argument("--host", default="127.0.0.1")
    p_serve.add_argument("--port", type=int, default=8765)
    p_serve.set_defaults(func=cmd_serve)

    p_translate = sub.add_parser("translate", help="翻译文本")
    p_translate.add_argument("--text")
    p_translate.add_argument("--file")
    p_translate.add_argument("--source", default="zh")
    p_translate.add_argument("--target", default="en")
    p_translate.add_argument("--brand", default="kingdee_cloud_star")
    p_translate.add_argument("--version", default="v8")
    p_translate.add_argument("--project", default="*", help="项目 id；* = 通用（默认）")
    p_translate.add_argument("--domain")
    p_translate.add_argument("--persona")
    p_translate.add_argument("--show-prompt", action="store_true")
    p_translate.add_argument("--json", action="store_true")
    p_translate.set_defaults(func=cmd_translate)

    p_teach = sub.add_parser("teach", help="写入一条纠错记忆（默认 candidate）")
    p_teach.add_argument("--source-text", required=True)
    p_teach.add_argument("--bad", required=True)
    p_teach.add_argument("--good", required=True)
    p_teach.add_argument("--source", default="zh")
    p_teach.add_argument("--target", default="en")
    p_teach.add_argument("--brand", default="kingdee_cloud_star")
    p_teach.add_argument("--version", default="v8")
    p_teach.add_argument("--project", default="*")
    p_teach.add_argument("--domain")
    p_teach.add_argument("--note")
    p_teach.add_argument("--approve", action="store_true")
    p_teach.set_defaults(func=cmd_teach)

    p_term = sub.add_parser("term", help="术语表操作")
    term_sub = p_term.add_subparsers(dest="term_cmd", required=True)
    p_add = term_sub.add_parser("add")
    p_add.add_argument("--source-term", required=True)
    p_add.add_argument("--target-term", required=True)
    p_add.add_argument("--source", default="zh")
    p_add.add_argument("--target", default="en")
    p_add.add_argument("--brand", default="kingdee_cloud_star")
    p_add.add_argument("--version", default="v8")
    p_add.add_argument("--project", default="*")
    p_add.add_argument("--domain")
    p_add.add_argument("--alias", action="append")
    p_add.add_argument("--note")
    p_add.add_argument("--approve", action="store_true")
    p_add.set_defaults(func=cmd_term)
    p_list = term_sub.add_parser("list")
    p_list.add_argument("--brand", default="kingdee_cloud_star")
    p_list.add_argument("--version", default="v8")
    p_list.add_argument("--project", default="*")
    p_list.add_argument("--source")
    p_list.add_argument("--target")
    p_list.add_argument("--status")
    p_list.add_argument("--query")
    p_list.set_defaults(func=cmd_term)
    for name in ("approve", "retire", "delete"):
        p_item = term_sub.add_parser(name)
        p_item.add_argument("--id", required=True)
        p_item.add_argument("--brand", default="kingdee_cloud_star")
        p_item.add_argument("--version", default="v8")
        p_item.set_defaults(func=cmd_term)

    p_review = sub.add_parser("review", help="列出待审核候选")
    p_review.add_argument("--brand", default="kingdee_cloud_star")
    p_review.add_argument("--version", default="v8")
    p_review.add_argument("--project", default="*")
    p_review.set_defaults(func=cmd_review)

    p_learn = sub.add_parser("learn", help="从文件学习候选术语/纠错")
    p_learn.add_argument("--file", required=True)
    p_learn.add_argument("--title")
    p_learn.add_argument("--kind", default="doc", choices=["doc", "chat", "other"])
    p_learn.add_argument("--source", default="zh")
    p_learn.add_argument("--target", default="en")
    p_learn.add_argument("--brand", default="kingdee_cloud_star")
    p_learn.add_argument("--version", default="v8")
    p_learn.add_argument("--project", default="*")
    p_learn.add_argument("--domain")
    p_learn.set_defaults(func=cmd_learn)

    p_persona = sub.add_parser("persona", help="人设管理")
    persona_sub = p_persona.add_subparsers(dest="persona_cmd", required=True)
    p_p_list = persona_sub.add_parser("list")
    p_p_list.set_defaults(func=cmd_persona)
    p_p_edit = persona_sub.add_parser("edit")
    p_p_edit.add_argument("--id", required=True)
    p_p_edit.add_argument("--name")
    p_p_edit.add_argument("--prompt")
    p_p_edit.set_defaults(func=cmd_persona)

    p_config = sub.add_parser("config", help="查看/修改配置")
    config_sub = p_config.add_subparsers(dest="config_cmd", required=True)
    p_c_show = config_sub.add_parser("show")
    p_c_show.set_defaults(func=cmd_config)
    p_c_set = config_sub.add_parser("set")
    p_c_set.add_argument("--backend", choices=["mock", "openai"])
    p_c_set.add_argument("--base-url")
    p_c_set.add_argument("--api-key")
    p_c_set.add_argument("--model")
    p_c_set.add_argument("--brand")
    p_c_set.add_argument("--version")
    p_c_set.set_defaults(func=cmd_config)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if not hasattr(args, "data_dir"):
        args.data_dir = None
    try:
        return args.func(args) or 0
    except KeyboardInterrupt:
        return 130
    except Exception as exc:  # noqa: BLE001 - friendly CLI error
        print(f"错误：{type(exc).__name__}: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
