"""Score run.py output against hand-checked answers.

Put <input>/<set>/expected.json next to the documents, shaped like
{"lc": {"lc_number": "...", ...}, "invoice": {...}, "bl": {...}} with only the
fields you have checked. Then:

  python eval.py samples out
"""
import json
import re
import sys
from collections import defaultdict
from pathlib import Path


def _same(a, b) -> bool:
    if isinstance(b, (int, float)) and not isinstance(b, bool):
        return isinstance(a, (int, float)) and abs(a - b) < 0.01
    if isinstance(b, list):
        return isinstance(a, list) and len(a) == len(b) and all(_same(x, y) for x, y in zip(a, b))
    norm = lambda s: re.sub(r"[^a-z0-9]", "", str(s).lower())
    return a is not None and norm(a) == norm(b)


def main(input_dir: Path, out_dir: Path):
    hits, totals, cost, misses = defaultdict(int), defaultdict(int), 0.0, []
    for exp_path in sorted(input_dir.glob("*/expected.json")):
        set_name = exp_path.parent.name
        result_path = out_dir / f"{set_name}.json"
        if not result_path.exists():  # sets saved by the web UI keep their result beside the files
            result_path = exp_path.parent / "result.json"
        if not result_path.exists():
            print(f"{set_name}: no output, run run.py first")
            continue
        expected = json.loads(exp_path.read_text(encoding="utf-8"))
        result = json.loads(result_path.read_text(encoding="utf-8"))
        cost += sum((f.get("usage") or {}).get("cost_usd", 0) for f in result["files"])
        for doc_type, fields in expected.items():
            got = result["documents"].get(doc_type, {})
            for field, want in fields.items():
                key = f"{doc_type}.{field}"
                totals[key] += 1
                if _same(got.get(field), want):
                    hits[key] += 1
                else:
                    misses.append(f"{set_name} {key}: got {got.get(field)!r}, want {want!r}")

    if not totals:
        print("No expected.json files found.")
        return
    print(f"{'field':40} accuracy")
    for key in sorted(totals):
        print(f"{key:40} {hits[key]}/{totals[key]}")
    all_hits, all_total = sum(hits.values()), sum(totals.values())
    print(f"\nOverall field accuracy: {all_hits}/{all_total} = {all_hits / all_total:.1%}")
    print(f"LLM cost: ${cost:.4f}")
    if misses:
        print("\nMisses:\n  " + "\n  ".join(misses))


if __name__ == "__main__":
    main(Path(sys.argv[1]), Path(sys.argv[2]))
