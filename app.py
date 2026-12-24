"""Local web UI: upload a presentation, see each document beside its extracted fields.

  python app.py            then open http://127.0.0.1:8000

Listens on localhost only. Uploads, results and any expected.json you save go
to ./uploads/<set_id>/, so `python eval.py uploads uploads` scores what you checked in the UI.
"""
import json
import re
import uuid
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import List

from fastapi import FastAPI, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles

from lc_extract import llm_extract
from lc_extract.schemas import SCHEMAS
from lc_extract.validate import check
from run import process_file

ROOT = Path(__file__).parent
UPLOADS = ROOT / "uploads"
UPLOADS.mkdir(exist_ok=True)
SET_ID_RE = re.compile(r"^[\w-]+$")

app = FastAPI(title="LC document extraction")


def _set_dir(set_id: str) -> Path:
    if not SET_ID_RE.match(set_id) or not (UPLOADS / set_id).is_dir():
        raise HTTPException(404, "No such set")
    return UPLOADS / set_id


def _safe_name(name: str) -> str:
    name = Path(name).name
    return re.sub(r"[^\w.\- ]", "_", name) or "file"


@app.post("/api/extract")
def extract(
    files: List[UploadFile] = File(...),
    types: List[str] = Form(...),
    model: str = Form(llm_extract.DEFAULT_MODEL),
    vision: bool = Form(False),
):
    if len(files) != len(types):
        raise HTTPException(400, "One type per file")
    if model not in llm_extract.PRICES:
        raise HTTPException(400, "Unknown model")
    set_id = datetime.now().strftime("%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:6]
    set_dir = UPLOADS / set_id
    set_dir.mkdir()
    args = SimpleNamespace(model=model, effort="low", vision=vision, min_conf=0.85)

    records, docs = [], {}
    for upload, doc_type in zip(files, types):
        if doc_type not in SCHEMAS:
            raise HTTPException(400, f"Unknown document type {doc_type}")
        path = set_dir / _safe_name(upload.filename)
        path.write_bytes(upload.file.read())
        try:
            rec = process_file(path, doc_type, args)
        except Exception as e:  # shown in the UI for that document
            rec = {"file": path.name, "doc_type": doc_type, "error": str(e), "text": ""}
        records.append(rec)
        if "fields" in rec:
            docs[doc_type] = rec["fields"]

    result = {
        "set": set_id,
        "model": model,
        "vision": vision,
        "documents": docs,
        "files": records,
        "issues": [
            {"rule": "extraction_failed", "severity": "error", "detail": f"{r['file']}: {r['error']}"}
            for r in records if "error" in r
        ] + check(docs.get("lc"), docs.get("invoice"), docs.get("bl")),
        "cost_usd": round(sum((r.get("usage") or {}).get("cost_usd", 0) for r in records), 6),
    }
    (set_dir / "result.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


@app.get("/api/status")
def status():
    return {"claude_key": llm_extract.has_credentials()}


@app.get("/api/sets")
def list_sets():
    out = []
    for d in sorted(UPLOADS.iterdir(), reverse=True):
        rp = d / "result.json"
        if rp.exists():
            r = json.loads(rp.read_text(encoding="utf-8"))
            out.append({"set": d.name, "files": [f["file"] for f in r["files"]],
                        "checked": (d / "expected.json").exists()})
    return out


@app.get("/api/sets/{set_id}")
def get_set(set_id: str):
    d = _set_dir(set_id)
    result = json.loads((d / "result.json").read_text(encoding="utf-8"))
    exp = d / "expected.json"
    result["expected"] = json.loads(exp.read_text(encoding="utf-8")) if exp.exists() else None
    return result


@app.post("/api/sets/{set_id}/expected")
def save_expected(set_id: str, expected: dict):
    d = _set_dir(set_id)
    unknown = set(expected) - set(SCHEMAS)
    if unknown:
        raise HTTPException(400, f"Unknown document types: {unknown}")
    (d / "expected.json").write_text(json.dumps(expected, indent=2), encoding="utf-8")
    return {"saved": sum(len(v) for v in expected.values())}


@app.get("/files/{set_id}/{name}")
def get_file(set_id: str, name: str):
    path = _set_dir(set_id) / _safe_name(name)
    if not path.is_file() or path.name in {"result.json", "expected.json"}:
        raise HTTPException(404, "No such file")
    return FileResponse(path)


app.mount("/", StaticFiles(directory=ROOT / "static", html=True), name="static")

if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
