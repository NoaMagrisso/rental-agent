"""Save a text corpus: the listings of a seed, each with an owner_description written by the model.

    python generate_text_corpus.py --seed 2126 --count 200 --tag text-v1   writes corpus/seed-2126-text-v1/
    ... --ids gen-0003,gen-0017   only these listings of the count are sent to the writer and saved

THIS CALLS THE MODEL (through llm_client, in main only). Run it only with Noa's approval for that run.

The skeleton comes from generator.build_corpus (GENERATOR_VERSION, real points), the texts from
text_stage.write_texts. Three files, in the format of generate_corpus.py (UTF-8, LF, no date):
- listings.json: the listings that got a text that passed the check, nothing else;
- answers.json: their answer records, with the failures of each attempt (text_attempts);
- manifest.json: what the corpus was built from, the failed listings with their failures, and
  the number of requests. No token counts: they differ between a fresh run and a resumed one
  (a cached answer costs nothing), and the corpus must not. They go to the run log in results/.

Nothing is written until every listing is done. When the run stops (a daily quota, an error), the
same command resumes it: every answer already received comes back from the cache.
"""

import argparse
import json
from datetime import datetime
from pathlib import Path

from generate_corpus import CORPUS_ROOT, DATA_FILES, _json_bytes, normalized_sha256
from generator import DATA, GENERATOR_VERSION, PointFor, Sources, build_corpus, load_sources, load_street_points
from text_stage import WRITER_PROMPT_VERSION, Generate, TextAnswer, TextRun, failure_warning, write_texts

CODE = Path(__file__).parent
CODE_FILES = ("text_stage.py",)  # the instruction and the check live here
RESULTS_ROOT = Path(__file__).parent / "results"


def log_path_of(out_dir: Path) -> str:
    """The corpus directory as written in a run log: relative to the repo, or only its name.

    A run log is committed, so it holds no absolute path (and no user name of the machine).
    """
    try:
        return Path(out_dir).resolve().relative_to(CODE.resolve()).as_posix()
    except ValueError:
        return Path(out_dir).name


def write_text_corpus(
    out_dir: Path,
    seed: int,
    count: int,
    sources: Sources,
    point_for: PointFor,
    generate: Generate,
    model: str,
    data: Path = DATA,
    overwrite: bool = False,
    ids: list[str] | None = None,
) -> tuple[list[Path], TextRun]:
    """Build the listings, write their texts and save the three files. A directory that holds files
    is refused before any call to the model.

    With ids, the corpus of the count is built as usual and only those listings are sent and saved,
    in listing order; each keeps the answer record it has in the whole corpus.
    """
    out_dir = Path(out_dir)
    if not overwrite and out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"{out_dir} already holds files; pass --overwrite to replace them")

    corpus = build_corpus(seed, count, sources, point_for)
    if ids is not None:
        known = {record.listing_id for _, record in corpus}
        if not ids or len(set(ids)) != len(ids) or not set(ids) <= known:
            raise ValueError(f"ids must be distinct listings of the count, at least one; got {ids}")
        corpus = [(listing, record) for listing, record in corpus if record.listing_id in ids]
    run = write_texts([record for _, record in corpus], sources.plan, generate)

    kept = [(listing, record) for listing, record in corpus if record.listing_id in run.texts]
    files = {
        "listings.json": _json_bytes([
            listing.model_copy(update={"owner_description": run.texts[listing.listing_id]}).model_dump(mode="json")
            for listing, _ in kept
        ]),
        "answers.json": _json_bytes([
            TextAnswer(**dict(record), text_attempts=run.attempts[record.listing_id]).model_dump(mode="json")
            for _, record in kept
        ]),
    }
    manifest = {
        "seed": seed,
        "count": count,
        "generator_version": GENERATOR_VERSION,
        "writer_prompt_version": WRITER_PROMPT_VERSION,
        "model": model,
        "data_files": {name: normalized_sha256((data / name).read_bytes()) for name in DATA_FILES},
        "code_files": {name: normalized_sha256((CODE / name).read_bytes()) for name in CODE_FILES},
        "corpus_files": {name: normalized_sha256(content) for name, content in files.items()},
        "written": len(kept),
        "failed_listings": {listing_id: run.attempts[listing_id] for listing_id in run.failed},
        "requests": run.requests,
        "ids": None if ids is None else [record.listing_id for _, record in corpus],
    }
    files["manifest.json"] = _json_bytes(manifest)

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, content in files.items():
        path = out_dir / name
        path.write_bytes(content)  # bytes: no newline translation on Windows
        paths.append(path)
    return paths, run


def main(
    argv: list[str] | None = None,
    root: Path = CORPUS_ROOT,
    results_root: Path = RESULTS_ROOT,
    generate: Generate | None = None,
    model: str | None = None,
    stats: dict | None = None,
) -> None:
    parser = argparse.ArgumentParser(description="Save a text corpus. Calls the model.")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--tag", required=True, help="the directory is corpus/seed-<seed>-<tag>/")
    parser.add_argument("--overwrite", action="store_true", help="replace the files of an existing corpus")
    parser.add_argument("--ids", help="comma-separated listing ids: send only these listings of the count")
    args = parser.parse_args(argv)
    ids = args.ids.split(",") if args.ids else None

    if generate is None:  # the real model: imported here only, so the tests never need the SDK
        import llm_client

        generate, model, stats = llm_client.generate_structured, llm_client.MODEL_ID, llm_client.stats

    run_at = datetime.now()
    out_dir = Path(root) / f"seed-{args.seed}-{args.tag}"
    paths, run = write_text_corpus(
        out_dir, args.seed, args.count, load_sources(), load_street_points(), generate, model,
        overwrite=args.overwrite, ids=ids,
    )
    for path in paths:
        print(f"written: {path} ({path.stat().st_size:,} bytes)")

    log = {
        "run_at": run_at.isoformat(timespec="seconds"),
        "model": model,
        "writer_prompt_version": WRITER_PROMPT_VERSION,
        "out_dir": log_path_of(out_dir),
        "requests": run.requests,
        "written": len(run.texts),
        "failed": len(run.failed),
        "ids": None if ids is None else sorted(run.attempts),
        **dict(stats or {}),
    }
    Path(results_root).mkdir(parents=True, exist_ok=True)
    log_path = Path(results_root) / f"{run_at:%Y-%m-%d_%H%M%S}_{model}_text-stage-{WRITER_PROMPT_VERSION}.json"
    log_path.write_text(json.dumps(log, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"requests: {run.requests}, written: {len(run.texts)}, failed: {len(run.failed)}")
    print(f"run log: {log_path}")
    warning = failure_warning(len(run.failed), args.count)
    if warning:
        print(warning)


if __name__ == "__main__":
    main()
