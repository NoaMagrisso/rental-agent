"""Ingest: join a corpus with a saved extractor run and merge the costs. Once, offline.

    python ingest.py --corpus corpus/seed-2126-text-v1 --extractor-run results/<run>.json

No model calls, no network. The extractor already read every listing in a measured run, and that
run saved its answers ("outputs"). Reading them from the results file means the search rests on
exactly the answers that were scored, and an ingest costs no model request.

Writes ingested/<corpus name>/listings.json (every listing with its text costs and merged costs)
and manifest.json (which corpus, which extractor run, which merge rules, and counts). The same
inputs give byte-identical files: UTF-8 without BOM, LF only, Hebrew not escaped, no date. The
files are derived, so a rerun replaces them.

An extractor run of another corpus is refused: the run records the sha256 of the listings it read.
"""

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path

from merge_costs import COST_NAMES, MERGE_RULES_VERSION, merge_costs
from schemas import IngestedListing, Listing, TextCosts

INGESTED_ROOT = Path(__file__).parent / "ingested"


def normalized_sha256(data: bytes) -> str:
    """sha256 after turning CRLF into LF, like the corpus manifest, so a git checkout does not change it."""
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def ingest(corpus_dir: Path, run_path: Path) -> tuple[list[IngestedListing], dict]:
    """The ingested listings and the manifest. Nothing is written here."""
    corpus_dir, run_path = Path(corpus_dir), Path(run_path)
    listings_bytes = (corpus_dir / "listings.json").read_bytes()
    run_bytes = run_path.read_bytes()
    run = json.loads(run_bytes)

    listings_hash = normalized_sha256(listings_bytes)
    if run["corpus_files"]["listings.json"] != listings_hash:
        raise ValueError(f"{run_path.name} is an extractor run of other listings, not of {corpus_dir.name}")

    listings = [Listing.model_validate(raw) for raw in json.loads(listings_bytes)]
    outputs = run["outputs"]
    without_output = [listing.listing_id for listing in listings if listing.listing_id not in outputs]
    if without_output:
        raise ValueError(f"{run_path.name} has no output for {len(without_output)} listings: {without_output[:5]}")

    ingested = []
    for listing in listings:
        text_costs = TextCosts.model_validate(outputs[listing.listing_id])
        costs = merge_costs(listing.field_costs, text_costs, listing.publication.advertiser_type)
        ingested.append(
            IngestedListing(**listing.model_dump(), text_costs=text_costs, costs=costs, features_from_text=None)
        )

    manifest = {
        "corpus": corpus_dir.name,
        "corpus_listings_sha256": listings_hash,
        "extractor_run": run_path.name,
        "extractor_run_sha256": normalized_sha256(run_bytes),
        "extractor_prompt_version": run["extractor_prompt_version"],
        "model": run["model"],
        "merge_rules_version": MERGE_RULES_VERSION,
        "features_from_text": "not extracted",
        "count": len(ingested),
        # Counts per cost, so a change of extractor run or of merge rules is visible in a diff.
        "sources": {name: dict(sorted(Counter(l.costs.sources[name] for l in ingested).items())) for name in COST_NAMES},
        "conflicts": {
            name: dict(sorted(Counter(l.costs.conflicts[name].kind for l in ingested if name in l.costs.conflicts).items()))
            for name in COST_NAMES
        },
    }
    return ingested, manifest


def write_ingested(out_dir: Path, ingested: list[IngestedListing], manifest: dict) -> list[Path]:
    out_dir = Path(out_dir)
    files = {"listings.json": _json_bytes([listing.model_dump(mode="json") for listing in ingested])}
    files["manifest.json"] = _json_bytes({**manifest, "listings_sha256": normalized_sha256(files["listings.json"])})
    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, content in files.items():
        path = out_dir / name
        path.write_bytes(content)  # bytes: no newline translation on Windows
        paths.append(path)
    return paths


def load_ingested(ingested_dir: Path) -> list[IngestedListing]:
    """Read the ingested listings back. Refuses a listings file that does not match its manifest."""
    ingested_dir = Path(ingested_dir)
    listings_bytes = (ingested_dir / "listings.json").read_bytes()
    manifest = json.loads((ingested_dir / "manifest.json").read_bytes())
    if manifest["listings_sha256"] != normalized_sha256(listings_bytes):
        raise ValueError(f"{ingested_dir}: listings.json does not match its manifest; run ingest.py again")
    return [IngestedListing.model_validate(raw) for raw in json.loads(listings_bytes)]


def main(argv: list[str] | None = None, root: Path = INGESTED_ROOT) -> None:
    parser = argparse.ArgumentParser(description="Join a corpus with a saved extractor run and merge the costs.")
    parser.add_argument("--corpus", type=Path, required=True, help="a text corpus directory, e.g. corpus/seed-2126-text-v1")
    parser.add_argument("--extractor-run", type=Path, required=True, help="a saved step 3a results file (.json)")
    args = parser.parse_args(argv)

    ingested, manifest = ingest(args.corpus, args.extractor_run)
    for path in write_ingested(Path(root) / args.corpus.name, ingested, manifest):
        print(f"written: {path} ({path.stat().st_size:,} bytes)")
    print(f"sources: {manifest['sources']}")
    print(f"conflicts: {manifest['conflicts']}")


if __name__ == "__main__":
    main()
