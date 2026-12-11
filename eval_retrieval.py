"""Measure the similarity search against the planted words. No model requests, no network.

    python eval_retrieval.py
    python eval_retrieval.py --neutral-query דירה    the same, and again with the neutral-query subtraction

The corpus has three planted words (text_plan.PLANTED), and its answer sheet says in which listing
texts each one is written. A query about a planted feature should bring those listings first. The
queries are in data/retrieval_eval_queries.json. Each one is scored for every way of turning a
listing's vectors into one similarity (embeddings.VARIANTS): the whole text (the baseline), the
best sentence, and the mean of the top two sentences.

With --neutral-query every variant is measured twice in the same run, on the same index and the
same queries: as it is, and with the neutral-query subtraction (embeddings.similarity). The report
then compares the two, with the number of different listings that fill the top-k places.

Precision and recall are reported at 3, 5 and 10 (KS), next to the MRR and the number of relevant
listings of each query. For every query the result keeps the first 10 listings with their scores
and the sentences each score was made from. The corpus is frozen and hashed, so a listing id and
the hash are enough: no whole listing text is copied into a result. The readable report adds a
sample for review by eye: three queries, the first three listings of each, with the whole text.

Every result opens with a run manifest (run_manifest.py): when, the git commit and whether the
tree had uncommitted changes, the configuration, the previous retrieval result and what changed
since it.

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
import run_manifest
from ingest import load_ingested, normalized_sha256

ROOT = Path(__file__).parent
QUERIES_PATH = ROOT / "data" / "retrieval_eval_queries.json"
INDEX_ROOT = ROOT / "index"
RESULTS = ROOT / "results"
RESULT_FILES = "*_retrieval-eval_*.json"  # the saved results of this measurement, for the previous run

KS = (3, 5, 10)  # precision and recall are measured at each of these
SAMPLE_QUERIES = 3  # the sample of the readable report: this many queries,
SAMPLE_TOP = 3  # and this many listings from the top of each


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


def metric_names(ks: list[int]) -> list[str]:
    """The metrics of one query: precision and recall at every k, then the reciprocal rank."""
    return [name for k in ks for name in (f"precision_at_{k}", f"recall_at_{k}")] + ["reciprocal_rank"]


def _mean(rows: list[dict], names: list[str]) -> dict:
    return {name: sum(row[name] for row in rows) / len(rows) for name in names}


def evaluate(
    index: embeddings.SentenceIndex,
    encode: embeddings.Encode,
    queries: list[dict],
    relevant: dict[str, set[str]],
    k: int = 5,
    ks: tuple[int, ...] = KS,
    listing_ids: list[str] | None = None,
    neutral_query: str | None = None,
) -> dict:
    """Every query under every variant. relevant maps a feature to the listings whose text states it.

    ks: precision and recall are measured at each of them. k is the main one, and must be one of
    them: the per-query table, the count of different listings and the comparison use it.
    neutral_query: measure with the neutral-query subtraction of embeddings.similarity. None = without.

    For every query the first max(ks) listings are kept: the id, the score, whether it is relevant,
    and the sentences the score was made from (their number in the listing text, score and words).
    """
    ks = sorted(ks)
    if k not in ks:
        raise ValueError(f"the main k ({k}) is not one of the ks measured: {ks}")
    listing_ids = list(index.listing_ids) if listing_ids is None else listing_ids
    names = metric_names(ks)
    # The sentences of a listing follow each other in the index: the first one gives every number.
    first_sentence: dict[int, int] = {}
    for position, listing in enumerate(index.sentence_listing.tolist()):
        first_sentence.setdefault(listing, position)

    def sentence(position: int, score: float) -> dict:
        number = position - first_sentence[int(index.sentence_listing[position])] + 1
        return {"number": number, "score": round(score, 6), "text": index.sentences[position]}

    by_variant = {}
    for variant in embeddings.VARIANTS:
        rows = []
        for query in queries:
            wanted = relevant[query["feature"]] & set(listing_ids)
            found = embeddings.similarity_with_sentences(index, query["text"], encode, listing_ids, variant, neutral_query)
            ranking = ranked({listing_id: score for listing_id, (score, _) in found.items()})
            row = {**query, "relevant": len(wanted), "chance": len(wanted) / len(listing_ids)}
            for at in ks:
                row[f"precision_at_{at}"] = precision_at_k(ranking, wanted, at)
                row[f"recall_at_{at}"] = recall_at_k(ranking, wanted, at)
            row["reciprocal_rank"] = reciprocal_rank(ranking, wanted)
            row["top"] = [
                {
                    "listing_id": listing_id,
                    "score": round(found[listing_id][0], 6),
                    "relevant": listing_id in wanted,
                    "sentences": [sentence(position, score) for position, score in found[listing_id][1]],
                }
                for listing_id in ranking[: ks[-1]]
            ]
            rows.append(row)
        by_variant[variant] = {
            "queries": rows,
            "mean": _mean(rows, names),
            # How many different listings fill the top-k places of all the queries together. Few of
            # them means the same listings come up whatever is asked.
            "distinct_in_top": len({entry["listing_id"] for row in rows for entry in row["top"][:k]}),
            "mean_by_kind": {
                kind: _mean([row for row in rows if row["kind"] == kind], names)
                for kind in sorted({row["kind"] for row in rows})
            },
            "mean_by_feature": {
                feature: _mean([row for row in rows if row["feature"] == feature], names)
                for feature in sorted({row["feature"] for row in rows})
            },
        }
    return {"k": k, "ks": ks, "listings": len(listing_ids), "neutral_query": neutral_query, "by_variant": by_variant}


def sample_queries(queries: list[dict], count: int = SAMPLE_QUERIES) -> list[dict]:
    """The queries of the sample: one of each kind, each of another feature while there is one.

    Chosen by the order of the queries file, never by a result, so the sample is the same in every
    run and two runs can be read side by side.
    """
    chosen: list[dict] = []
    for kind in dict.fromkeys(query["kind"] for query in queries):
        of_kind = [query for query in queries if query["kind"] == kind]
        used = {query["feature"] for query in chosen}
        chosen.append(next((query for query in of_kind if query["feature"] not in used), of_kind[0]))
    return chosen[:count]


def _sample_markdown(report: dict, texts: dict[str, str]) -> list[str]:
    """For each sample query, the first listings under the default variant, each with its whole text."""
    k = report["k"]
    variant = embeddings.DEFAULT_VARIANT
    rows = report["by_variant"][variant]["queries"]
    lines = [
        "## A sample to review by eye",
        "",
        f"One query of each kind, each of another feature: the same queries in every run, not chosen by their result. "
        f"For each, the first {SAMPLE_TOP} listings under {variant}, with the whole text of the listing and the sentences "
        "its score was made from. Relevant = the planted word of the query's feature is written in the text.",
        "",
    ]
    for query in sample_queries(rows):
        lines += [
            f'### "{query["text"]}" ({query["feature"]}, {query["kind"]})',
            "",
            f"{query['relevant']} relevant listings. Precision at {k}: {query[f'precision_at_{k}']:.2f}.",
            "",
        ]
        for place, entry in enumerate(query["top"][:SAMPLE_TOP], start=1):
            lines.append(
                f"**{place}. {entry['listing_id']}**, score {entry['score']:.3f}, relevant: {'yes' if entry['relevant'] else 'no'}"
            )
            lines.append("")
            lines += [f"- sentence {s['number']}, score {s['score']:.3f}: {s['text']}" for s in entry["sentences"]]
            lines += ["", "> " + texts[entry["listing_id"]].replace("\n", "\n> "), ""]
    return lines


def to_markdown(report: dict, texts: dict[str, str] | None = None) -> str:
    """The readable report. texts (listing id to its whole text) adds the sample; without it there is none."""
    k, ks = report["k"], report["ks"]
    names = metric_names(ks)
    columns = " | ".join(f"precision at {at} | recall at {at}" for at in ks) + " | MRR"

    def table(title: str, key: str | None, group: str | None) -> list[str]:
        lines = [f"### {title}", "", f"| variant | {columns} |", "|---|" + "---|" * len(names)]
        for variant, data in report["by_variant"].items():
            mean = data["mean"] if key is None else data[key][group]
            lines.append(f"| {variant} | " + " | ".join(f"{mean[name]:.2f}" for name in names) + " |")
        return lines + [""]

    first = next(iter(report["by_variant"].values()))
    lines = ["# Retrieval measurement against the planted words", ""]
    lines += [
        f"{report['listings']} listings, {len(first['queries'])} queries. "
        f"Precision and recall at {', '.join(str(at) for at in ks)}; the main k is {k}.",
        "",
    ]
    if report.get("run_manifest"):
        lines += ["## Run manifest", ""] + [f"- {line}" for line in run_manifest.in_words(report["run_manifest"])] + [""]
    lines += table("All queries", None, None)
    for kind in first["mean_by_kind"]:
        lines += table(f"Queries of kind: {kind}", "mean_by_kind", kind)
    for feature in first["mean_by_feature"]:
        lines += table(f"Feature: {feature}", "mean_by_feature", feature)

    variants = list(report["by_variant"])
    lines += [f"### Every query: precision at {k}", ""]
    lines += ["| feature | kind | query | relevant listings | chance | " + " | ".join(variants) + " |"]
    lines += ["|---|---|---|---|---|" + "---|" * len(variants)]
    for i, query in enumerate(first["queries"]):
        scores = " | ".join(f"{report['by_variant'][v]['queries'][i][f'precision_at_{k}']:.2f}" for v in variants)
        lines.append(
            f"| {query['feature']} | {query['kind']} | {query['text']} | {query['relevant']} | {query['chance']:.2f} | {scores} |"
        )

    default = embeddings.DEFAULT_VARIANT
    lines += ["", f"### Every query under {default}: precision and recall at every k", ""]
    lines += [f"| query | relevant listings | {columns} |", "|---|---|" + "---|" * len(names)]
    for query in report["by_variant"][default]["queries"]:
        lines.append(f"| {query['text']} | {query['relevant']} | " + " | ".join(f"{query[name]:.2f}" for name in names) + " |")

    if texts is not None:
        lines += [""] + _sample_markdown(report, texts)
    return "\n".join(lines).rstrip("\n") + "\n"


def comparison_markdown(plain: dict, corrected: dict) -> str:
    """The same measurement without and with the neutral-query subtraction, side by side."""
    if plain["neutral_query"] is not None or corrected["neutral_query"] is None:
        raise ValueError("a comparison takes a report without a neutral query, then one with it")
    k = plain["k"]
    variants = list(plain["by_variant"])
    sides = (("no", plain), ("yes", corrected))
    first = plain["by_variant"][variants[0]]
    places = k * len(first["queries"])

    lines = ["## With and without the neutral-query subtraction", ""]
    lines += [
        f'Neutral query: "{corrected["neutral_query"]}", encoded like any query. With the subtraction, every sentence '
        "(and every whole text) loses its score for the neutral query before a listing's best sentences are picked.",
        "",
    ]
    lines += [f"| variant | subtraction | precision at {k} | MRR | different listings in the top {k} (of {places} places) |"]
    lines += ["|---|---|---|---|---|"]
    for variant in variants:
        for label, report in sides:
            data = report["by_variant"][variant]
            mean = data["mean"]
            lines.append(
                f"| {variant} | {label} | {mean[f'precision_at_{k}']:.2f} | {mean['reciprocal_rank']:.2f} | {data['distinct_in_top']} |"
            )

    kinds = list(first["mean_by_kind"])
    lines += ["", f"### Precision at {k} by kind of query", "", "| variant | subtraction | " + " | ".join(kinds) + " |"]
    lines += ["|---|---|" + "---|" * len(kinds)]
    for variant in variants:
        for label, report in sides:
            by_kind = report["by_variant"][variant]["mean_by_kind"]
            lines.append(f"| {variant} | {label} | " + " | ".join(f"{by_kind[kind][f'precision_at_{k}']:.2f}" for kind in kinds) + " |")

    lines += ["", f"### Every query: precision at {k}, without → with the subtraction", ""]
    lines += ["| feature | kind | query | " + " | ".join(variants) + " |", "|---|---|---|" + "---|" * len(variants)]
    for i, query in enumerate(first["queries"]):
        cells = " | ".join(
            f"{plain['by_variant'][v]['queries'][i][f'precision_at_{k}']:.2f} → "
            f"{corrected['by_variant'][v]['queries'][i][f'precision_at_{k}']:.2f}"
            for v in variants
        )
        lines.append(f"| {query['feature']} | {query['kind']} | {query['text']} | {cells} |")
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
    parser.add_argument("--k", type=int, default=5, choices=KS, help="the main k, one of the ks that are measured")
    parser.add_argument(
        "--neutral-query",
        help="also measure every variant with this neutral query subtracted (embeddings.similarity), and compare",
    )
    args = parser.parse_args(argv)

    index_dir = INDEX_ROOT / args.ingested.name
    index, encode, build_seconds = load_or_build_index(args.ingested, index_dir)
    ingested = load_ingested(args.ingested)
    # Only active listings enter the search, so only they are ranked here.
    active = [listing.listing_id for listing in ingested if listing.publication.status == "active"]
    texts = {listing.listing_id: listing.owner_description for listing in ingested}
    queries_bytes = QUERIES_PATH.read_bytes()
    queries = json.loads(queries_bytes)["queries"]

    relevant = planted_in_text(args.corpus)
    report = evaluate(index, encode, queries, relevant, k=args.k, listing_ids=active)
    corrected = None
    if args.neutral_query:
        corrected = evaluate(index, encode, queries, relevant, k=args.k, listing_ids=active, neutral_query=args.neutral_query)

    run_at = datetime.now()
    # The manifest is built before this run writes its file, so the latest saved result is the previous run.
    configuration = run_manifest.configuration(args.ingested, index_dir, neutral_query=args.neutral_query)
    configuration.update(
        variants_measured=list(embeddings.VARIANTS),
        ks=list(KS),
        k=args.k,
        queries_sha256=normalized_sha256(queries_bytes),
        corpus_answers_sha256=normalized_sha256((args.corpus / "answers.json").read_bytes()),
    )
    manifest = run_manifest.build(
        "retrieval-eval", run_at, run_manifest.git_state(ROOT), configuration, run_manifest.latest_result(RESULTS, RESULT_FILES)
    )
    report = {
        "run_manifest": manifest,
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
            "The run manifest records the same settings for every kind of run. This measurement does not use the "
            "similarity weight, the two prompt versions or a language model; with --neutral-query, the configuration "
            "names the neutral query and the run measures every variant both without it and with it.",
            "Each returned listing is kept by its id, with its score and the sentences the score was made from. "
            "The whole texts are in the ingested listings file named by its sha256 in the run manifest.",
        ],
        **report,
    }
    if corrected is not None:
        # The same queries, listings and index, measured again in this run with the subtraction.
        report["with_neutral_query"] = corrected

    stem = f"{run_at:%Y-%m-%d_%H%M%S}_retrieval-eval_{index.model.split('/')[-1]}"
    if corrected is not None:
        stem += "_neutral-query"
    RESULTS.mkdir(exist_ok=True)
    (RESULTS / (stem + ".json")).write_bytes((json.dumps(report, ensure_ascii=False, indent=2) + "\n").encode("utf-8"))
    markdown = to_markdown(report, texts)
    if corrected is not None:
        markdown += "\n" + comparison_markdown(report, corrected)
    (RESULTS / (stem + ".md")).write_bytes(markdown.encode("utf-8"))
    print(markdown)
    print(f"saved: results/{stem}.json and .md")


if __name__ == "__main__":
    main()
