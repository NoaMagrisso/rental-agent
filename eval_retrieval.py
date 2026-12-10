"""Measure the similarity search against the planted words. No model requests, no network.

    python eval_retrieval.py

The corpus has three planted words (text_plan.PLANTED), and its answer sheet says in which listing
texts each one is written. A query about a planted feature should bring those listings first. The
queries are in data/retrieval_eval_queries.json. Each one is scored for every way of turning a
listing's vectors into one similarity (embeddings.VARIANTS): the whole text (the baseline), the
best sentence, and the mean of the top two sentences.

Only the similarity is measured here: no hard requirement, no rules score. The embedding model
runs on this machine from the local cache; nothing is sent to the language model. Writes a JSON
and a markdown report to results/.
"""

import argparse
import json
import time
from datetime import datetime
from pathlib import Path

import embeddings
from ingest import load_ingested, normalized_sha256

ROOT = Path(__file__).parent
QUERIES_PATH = ROOT / "data" / "retrieval_eval_queries.json"
INDEX_ROOT = ROOT / "index"
RESULTS = ROOT / "results"
METRICS = ("precision_at_k", "recall_at_k", "reciprocal_rank")


def precision_at_k(ranking: list[str], relevant: set[str], k: int) -> float:
    """The share of the first k places that hold a relevant listing."""
    return sum(listing_id in relevant for listing_id in ranking[:k]) / k


def recall_at_k(ranking: list[str], relevant: set[str], k: int) -> float:
    """The share of all relevant listings found in the first k places. At most k / len(relevant)."""
    return sum(listing_id in relevant for listing_id in ranking[:k]) / len(relevant)


def reciprocal_rank(ranking: list[str], relevant: set[str]) -> float:
    """1 over the place of the first relevant listing; 0 when none is in the ranking."""
    for place, listing_id in enumerate(ranking, start=1):
        if listing_id in relevant:
            return 1 / place
    return 0.0


def ranked(scores: dict[str, float]) -> list[str]:
    """Listing ids from the most similar down. Equal scores go by the id, so the order is fixed."""
    return sorted(scores, key=lambda listing_id: (-scores[listing_id], listing_id))


def _mean(rows: list[dict]) -> dict:
    return {metric: sum(row[metric] for row in rows) / len(rows) for metric in METRICS}


def evaluate(
    index: embeddings.SentenceIndex,
    encode: embeddings.Encode,
    queries: list[dict],
    relevant: dict[str, set[str]],
    k: int = 5,
    listing_ids: list[str] | None = None,
) -> dict:
    """Every query under every variant. relevant maps a feature to the listings whose text states it."""
    listing_ids = list(index.listing_ids) if listing_ids is None else listing_ids
    by_variant = {}
    for variant in embeddings.VARIANTS:
        rows = []
        for query in queries:
            wanted = relevant[query["feature"]] & set(listing_ids)
            ranking = ranked(embeddings.similarity(index, query["text"], encode, listing_ids, variant))
            rows.append(
                {
                    **query,
                    "relevant": len(wanted),
                    "chance": len(wanted) / len(listing_ids),
                    "precision_at_k": precision_at_k(ranking, wanted, k),
                    "recall_at_k": recall_at_k(ranking, wanted, k),
                    "reciprocal_rank": reciprocal_rank(ranking, wanted),
                    "top": ranking[:k],
                }
            )
        by_variant[variant] = {
            "queries": rows,
            "mean": _mean(rows),
            "mean_by_kind": {
                kind: _mean([row for row in rows if row["kind"] == kind]) for kind in sorted({row["kind"] for row in rows})
            },
            "mean_by_feature": {
                feature: _mean([row for row in rows if row["feature"] == feature])
                for feature in sorted({row["feature"] for row in rows})
            },
        }
    return {"k": k, "listings": len(listing_ids), "by_variant": by_variant}


def to_markdown(report: dict) -> str:
    k = report["k"]
    header = f"| | precision at {k} | recall at {k} | MRR |\n|---|---|---|---|"

    def table(title: str, key: str | None, group: str | None) -> list[str]:
        lines = [f"### {title}", "", header.replace("| |", "| variant |", 1)]
        for variant, data in report["by_variant"].items():
            mean = data["mean"] if key is None else data[key][group]
            lines.append(
                f"| {variant} | {mean['precision_at_k']:.2f} | {mean['recall_at_k']:.2f} | {mean['reciprocal_rank']:.2f} |"
            )
        return lines + [""]

    first = next(iter(report["by_variant"].values()))
    lines = ["# Retrieval measurement against the planted words", ""]
    lines += [f"{report['listings']} listings, {len(first['queries'])} queries, k = {k}.", ""]
    lines += table("All queries", None, None)
    for kind in first["mean_by_kind"]:
        lines += table(f"Queries of kind: {kind}", "mean_by_kind", kind)
    for feature in first["mean_by_feature"]:
        lines += table(f"Feature: {feature}", "mean_by_feature", feature)

    variants = list(report["by_variant"])
    lines += [f"### Every query: precision at {k}", "", "| feature | kind | query | chance | " + " | ".join(variants) + " |"]
    lines += ["|---|---|---|---|" + "---|" * len(variants)]
    for i, query in enumerate(first["queries"]):
        scores = " | ".join(f"{report['by_variant'][v]['queries'][i]['precision_at_k']:.2f}" for v in variants)
        lines.append(f"| {query['feature']} | {query['kind']} | {query['text']} | {query['chance']:.2f} | {scores} |")
    return "\n".join(lines) + "\n"


def planted_words(corpus_dir: Path) -> dict[str, str]:
    """The planted word of each feature, as the corpus answer sheet records it."""
    answers = json.loads((Path(corpus_dir) / "answers.json").read_text(encoding="utf-8"))
    return {feature: plan["word"] for feature, plan in answers[0]["text_plan"]["planted"].items()}


def planted_in_text(corpus_dir: Path) -> dict[str, set[str]]:
    """For each planted feature, the listings whose text has its word."""
    answers = json.loads((Path(corpus_dir) / "answers.json").read_text(encoding="utf-8"))
    relevant: dict[str, set[str]] = {}
    for answer in answers:
        for feature, plan in answer["text_plan"]["planted"].items():
            if plan["in_text"]:
                relevant.setdefault(feature, set()).add(answer["listing_id"])
    return relevant


def load_or_build_index(ingested_dir: Path, index_dir: Path) -> tuple[embeddings.SentenceIndex, embeddings.Encode, float]:
    """The saved index of these listings, or a new one. Also the encoder, and the seconds a build took (0 = loaded)."""
    listings_sha256 = json.loads((ingested_dir / "manifest.json").read_text(encoding="utf-8"))["listings_sha256"]
    encode = embeddings.e5_encoder()
    try:
        return embeddings.load_index(index_dir, embeddings.E5_MODEL, listings_sha256), encode, 0.0
    except (FileNotFoundError, ValueError):
        pass
    texts = {listing.listing_id: listing.owner_description for listing in load_ingested(ingested_dir)}
    started = time.perf_counter()
    index = embeddings.build_index(texts, encode, embeddings.E5_MODEL, listings_sha256)
    seconds = time.perf_counter() - started
    embeddings.save_index(index, index_dir)
    return index, encode, seconds


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Measure the similarity search against the planted words.")
    parser.add_argument("--ingested", type=Path, default=ROOT / "ingested" / "seed-2126-text-v1")
    parser.add_argument("--corpus", type=Path, default=ROOT / "corpus" / "seed-2126-text-v1")
    parser.add_argument("--k", type=int, default=5)
    args = parser.parse_args(argv)

    index, encode, build_seconds = load_or_build_index(args.ingested, INDEX_ROOT / args.ingested.name)
    # Only active listings enter the search, so only they are ranked here.
    active = [l.listing_id for l in load_ingested(args.ingested) if l.publication.status == "active"]
    queries_bytes = QUERIES_PATH.read_bytes()
    queries = json.loads(queries_bytes)["queries"]

    report = evaluate(index, encode, queries, planted_in_text(args.corpus), k=args.k, listing_ids=active)
    run_at = datetime.now()
    report = {
        "run_at": run_at.isoformat(timespec="seconds"),
        "embedding_model": index.model,
        "ingested": args.ingested.name,
        "ingested_listings_sha256": index.listings_sha256,
        "queries_sha256": normalized_sha256(queries_bytes),
        "sentences": len(index.sentences),
        "index_build_seconds": round(build_seconds, 1),
        "model_requests": 0,
        "notes": [
            "Only the similarity is measured: no hard requirement and no rules score.",
            "A listing is relevant when the planted word of the query's feature is written in its text. "
            "A text that says the same thing in other words is counted as not relevant.",
            "The corpus has no negated planted word, so negation is not measured.",
            "When more than k listings are relevant, recall at k cannot reach 1.",
            "The queries were written by hand for this measurement. Few queries: one run, no confidence interval.",
        ],
        **report,
    }

    stem = f"{run_at:%Y-%m-%d_%H%M%S}_retrieval-eval_{index.model.split('/')[-1]}"
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / (stem + ".json")).write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    markdown = to_markdown(report)
    (RESULTS / (stem + ".md")).write_bytes(markdown.encode("utf-8"))
    print(markdown)
    print(f"saved: results/{stem}.json and .md")


if __name__ == "__main__":
    main()
