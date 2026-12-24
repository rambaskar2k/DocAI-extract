"""Extract every document set in a folder.

Layout: <input>/<set_name>/ holds one LC presentation (lc.*, invoice.*, bl.*).
Writes <out>/<set_name>.json with fields, the route each file took, cost and validation flags.

  python run.py samples --out out                  # PaddleOCR for scans, Opus 5.5 for extraction
  python run.py samples --model claude-haiku-5-5   # cheaper extraction model
  python run.py samples --vision                   # send scans to Claude directly, no OCR
"""
import argparse
import json
from pathlib import Path

from lc_extract import llm_extract, ocr
from lc_extract.mt700 import parse_mt700
from lc_extract.triage import doc_type_from_name, route
from lc_extract.validate import check


def process_file(path: Path, doc_type: str, args) -> dict:
    how, text = route(path)
    rec = {"file": path.name, "doc_type": doc_type, "route": how, "usage": None, "text": text}

    if how == "mt700" and doc_type == "lc":
        rec["fields"] = parse_mt700(text).model_dump()
        return rec

    if how == "ocr":
        if args.vision:
            rec["route"] = "vision"
            rec["fields"], rec["usage"] = llm_extract.extract(doc_type, file=path, model=args.model, effort=args.effort)
            return rec
        text, conf = ocr.paddle_ocr(path)
        rec["route"], rec["ocr_confidence"] = "paddle", round(conf, 3)
        if conf < args.min_conf:
            sarvam_text = ocr.sarvam_ocr(path)
            if sarvam_text:
                text, rec["route"] = sarvam_text, "sarvam"
        rec["text"] = text

    rec["fields"], rec["usage"] = llm_extract.extract(doc_type, text=text, model=args.model, effort=args.effort)
    return rec


def main():
    p = argparse.ArgumentParser()
    p.add_argument("input", type=Path)
    p.add_argument("--out", type=Path, default=Path("out"))
    p.add_argument("--model", default=llm_extract.DEFAULT_MODEL)
    p.add_argument("--effort", default="low", choices=["low", "medium", "high", "xhigh", "max"])
    p.add_argument("--vision", action="store_true", help="Send scanned pages to Claude instead of OCR")
    p.add_argument("--min-conf", type=float, default=0.85, help="Below this PaddleOCR confidence, try Sarvam")
    args = p.parse_args()
    args.out.mkdir(parents=True, exist_ok=True)

    total_cost = 0.0
    for set_dir in sorted(d for d in args.input.iterdir() if d.is_dir()):
        docs, files = {}, []
        for path in sorted(set_dir.iterdir()):
            if path.name == "expected.json" or path.is_dir():
                continue
            doc_type = doc_type_from_name(path)
            if doc_type == "unknown":
                print(f"  skip {path.name}: name it lc_*, invoice_* or bl_*")
                continue
            try:
                rec = process_file(path, doc_type, args)
            except Exception as e:  # keep going; the failure is recorded for review
                rec = {"file": path.name, "doc_type": doc_type, "error": str(e)}
            rec.pop("text", None)  # keep the batch output small
            files.append(rec)
            if "fields" in rec:
                docs[doc_type] = rec["fields"]
            if rec.get("usage"):
                total_cost += rec["usage"]["cost_usd"]

        result = {
            "set": set_dir.name,
            "documents": docs,
            "files": files,
            "issues": check(docs.get("lc"), docs.get("invoice"), docs.get("bl")),
        }
        (args.out / f"{set_dir.name}.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
        routes = ", ".join(f"{f['file']}->{f.get('route', 'error')}" for f in files)
        print(f"{set_dir.name}: {routes}; {len(result['issues'])} flag(s)")

    print(f"LLM cost this run: ${total_cost:.4f}")


if __name__ == "__main__":
    main()
