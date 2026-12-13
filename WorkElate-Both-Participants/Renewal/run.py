"""CLI entrypoint: python run.py <folder> --out <file.jsonl>."""
import argparse
import sys
from pathlib import Path

from renewal.engine import RenewalEngine
from renewal.loader import LoadError, load_questions
from renewal.serialize import dumps_jsonl_line
from renewal.store import RecordStore


def run_folder(folder: Path, out_path: Path) -> int:
    store = RecordStore.from_folder(folder)
    questions = load_questions(folder)
    engine = RenewalEngine(store)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("w", encoding="utf-8", newline="\n") as handle:
        for q in questions:
            row = engine.answer(q)
            handle.write(dumps_jsonl_line(row) + "\n")
    return len(questions)


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description="Evaluate WorkElate Renewal questions to JSONL.")
    parser.add_argument("folder", type=Path, help="Directory containing JSONL data tables and questions.jsonl")
    parser.add_argument("--out", type=Path, required=True, help="Output JSONL file path")
    args = parser.parse_args(argv)
    try:
        run_folder(args.folder, args.out)
    except (LoadError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
