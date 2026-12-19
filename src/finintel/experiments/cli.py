"""An offline-first command for controlled RAG comparisons."""

import argparse
import json
import os
from pathlib import Path

from .annotations import export_reviewed, inspect_packet
from .comparison import prepare, run


def main():
    parser = argparse.ArgumentParser(prog="finintel-experiment")
    sub = parser.add_subparsers(dest="command", required=True)
    freeze = sub.add_parser("prepare", help="Freeze identical contexts; makes no API calls")
    freeze.add_argument("cases", type=Path)
    freeze.add_argument("--corpora", type=Path, required=True)
    freeze.add_argument("--output", type=Path, required=True)
    freeze.add_argument(
        "--method", choices=["bm25", "dense", "hybrid", "hybrid_rerank"], default="bm25"
    )
    freeze.add_argument("--model-lock", type=Path, default=Path("configs/model-lock.json"))
    live = sub.add_parser("run", help="Run a bounded, paid API comparison")
    live.add_argument("prepared", type=Path)
    live.add_argument("--output", type=Path, required=True)
    live.add_argument("--max-requests", type=int, required=True)
    live.add_argument("--max-output-tokens", type=int, default=5000)
    live.add_argument("--resume", action="store_true")
    review = sub.add_parser(
        "review-check", help="Check annotation completeness; does not approve labels"
    )
    review.add_argument("packet", type=Path)
    export = sub.add_parser(
        "review-export", help="Export only a fully reviewed packet with verified PDF hashes"
    )
    export.add_argument("packet", type=Path)
    export.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    try:
        if args.command == "prepare":
            revisions = json.loads(args.model_lock.read_text()) if args.model_lock.exists() else {}
            result = prepare(args.cases, args.corpora, args.output, args.method, revisions)
        elif args.command == "review-check":
            result = inspect_packet(json.loads(args.packet.read_text()))
            result.pop("cases")
        elif args.command == "review-export":
            result = export_reviewed(args.packet, args.output)
        else:
            result = run(
                args.prepared,
                args.output,
                os.environ.get("OPENAI_API_KEY", ""),
                os.environ.get("FININTEL_LLM_MODEL", ""),
                os.environ.get("FININTEL_LLM_EFFORT", "xhigh"),
                args.max_requests,
                args.max_output_tokens,
                args.resume,
            )
    except (ValueError, OSError) as exc:
        parser.error(str(exc))
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    main()
