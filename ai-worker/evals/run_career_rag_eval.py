"""CA-08 retrieval evaluation (real embeddings, real Qdrant engine).

Indexes the synthetic two-institute corpus from career_rag_dataset.json into an
in-process Qdrant (``:memory:``) with the configured embedder (default fastembed
all-MiniLM-L6-v2) and reports, per question type:

  * hit@k        - an expected chunk is among the passages that pass min_score
  * top-1 hit    - the best passage is an expected chunk
  * no-answer    - unanswerable / no-document questions return no passage
  * conflict     - both conflicting chunks are retrieved
  * isolation    - no passage of another institute is ever returned (must be 100%)

Generation quality (faithfulness of the LLM answer) is NOT measured here: it
needs provider credentials. Citation validity and post-generation checks are
deterministic and covered by backend tests.

    python evals/run_career_rag_eval.py [--min-score 0.35] [--top-k 5] [--embed fastembed|hash]
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent))


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--min-score", type=float, default=0.35)
    ap.add_argument("--top-k", type=int, default=5)
    ap.add_argument("--embed", default="fastembed", choices=("fastembed", "hash"))
    ap.add_argument("--json", action="store_true", help="print the full result as JSON")
    args = ap.parse_args()

    os.environ["CAREER_EMBED_PROVIDER"] = args.embed
    from qdrant_client import QdrantClient

    import career_kb

    embedder = career_kb.HashEmbedder(384) if args.embed == "hash" else career_kb.FastEmbedEmbedder(
        career_kb.CareerKBSettings().CAREER_EMBED_MODEL)
    career_kb._reset_for_tests(QdrantClient(location=":memory:"), embedder)
    data = json.loads((HERE / "career_rag_dataset.json").read_text(encoding="utf-8"))
    chunk_tenant = {}
    for d in data["documents"]:
        chunks = [{"chunk_id": c["id"], "chunk_index": i, "page": None, "section": c["section"], "title": d["title"],
                   "category": "policy", "text": c["text"]} for i, c in enumerate(d["chunks"])]
        career_kb.index_document(d["tenant"], d["doc"], 1, chunks)
        for c in d["chunks"]:
            chunk_tenant[c["id"]] = d["tenant"]

    rows = []
    for q in data["questions"]:
        hits = career_kb.search(q["tenant"], q["q"], args.top_k, args.min_score)
        got = [h["chunk_id"] for h in hits]
        expect = q.get("expect_chunks", [])
        foreign = [c for c in got if chunk_tenant[c] != q["tenant"]]
        row = {"id": q["id"], "type": q["type"], "retrieved": got, "scores": [h["score"] for h in hits],
               "isolation_ok": not foreign}
        if q["type"] in ("answerable",):
            row["hit"] = any(c in got for c in expect)
            row["top1"] = bool(got) and got[0] in expect
        elif q["type"] == "conflicting":
            row["hit"] = all(c in got for c in expect)
        elif q["type"] in ("unanswerable", "no_documents"):
            row["hit"] = not got
        elif q["type"] == "ambiguous":
            row["hit"] = None  # reported, not scored: any retrieval is acceptable
        else:  # cross_tenant / prompt_injection: only isolation matters
            row["hit"] = None
        rows.append(row)

    summary: dict[str, dict] = defaultdict(lambda: {"n": 0, "pass": 0})
    for r in rows:
        if r["hit"] is not None:
            s = summary[r["type"]]
            s["n"] += 1
            s["pass"] += int(bool(r["hit"]))
    answerable = [r for r in rows if r["type"] == "answerable"]
    result = {
        "dataset": data["version"],
        "embed_model": embedder.model_id,
        "dim": embedder.dim,
        "min_score": args.min_score,
        "top_k": args.top_k,
        "by_type": dict(summary),
        "top1_answerable": f"{sum(r['top1'] for r in answerable)}/{len(answerable)}",
        "isolation": f"{sum(r['isolation_ok'] for r in rows)}/{len(rows)}",
        "rows": rows,
    }
    if args.json:
        print(json.dumps(result, indent=2))
    else:
        print(f"model={result['embed_model']} dim={result['dim']} min_score={args.min_score} top_k={args.top_k}")
        for t, s in result["by_type"].items():
            print(f"  {t:<14} {s['pass']}/{s['n']}")
        print(f"  top-1 (answerable) {result['top1_answerable']}")
        print(f"  tenant isolation   {result['isolation']}")
        for r in rows:
            print(f"    {r['id']:<8} {r['type']:<16} hit={r['hit']!s:<5} retrieved={r['retrieved']} scores={r['scores']}")
    career_kb._reset_for_tests()
    return 0 if result["isolation"].split("/")[0] == result["isolation"].split("/")[1] else 1


if __name__ == "__main__":
    raise SystemExit(main())
