"""Save a corpus of synthetic listings: listings.json, answers.json and manifest.json.

    python generate_corpus.py --seed 2126 --count 200     writes corpus/seed-2126/

No model calls, no network. The listings come from generator.build_corpus, with the real point
function. The same seed, count, GENERATOR_VERSION and data files give byte-identical files:
UTF-8 without BOM, LF only, Hebrew not escaped, no date anywhere.

listings.json holds only what the model will see. answers.json holds the answer records, read
only by test code. manifest.json says what the corpus was built from: the seed, the count, the
generator version, and the sha256 of each data file and of the two corpus files. A hash is taken
after turning CRLF into LF, so a git checkout that changes line endings does not change it.

A directory that already holds files is never overwritten without --overwrite: a saved corpus is
the record of a measured state.
"""

import argparse
import hashlib
import json
from pathlib import Path

from generator import DATA, GENERATOR_VERSION, Sources, PointFor, build_corpus, load_sources, load_street_points

CORPUS_ROOT = Path(__file__).parent / "corpus"
DATA_FILES = ("locations.json", "price_source.md", "generator_assumptions.md", "street_geometry.json", "text_plan.md")


def normalized_sha256(data: bytes) -> str:
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def _json_bytes(value) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode("utf-8")


def write_corpus(
    out_dir: Path,
    seed: int,
    count: int,
    sources: Sources,
    point_for: PointFor,
    data: Path = DATA,
    overwrite: bool = False,
) -> list[Path]:
    """Build the corpus and write its three files. Nothing is written if a file would be overwritten."""
    out_dir = Path(out_dir)
    if not overwrite and out_dir.exists() and any(out_dir.iterdir()):
        raise FileExistsError(f"{out_dir} already holds files; pass --overwrite to replace them")

    corpus = build_corpus(seed, count, sources, point_for)
    files = {
        "listings.json": _json_bytes([listing.model_dump(mode="json") for listing, _ in corpus]),
        "answers.json": _json_bytes([record.model_dump(mode="json") for _, record in corpus]),
    }
    manifest = {
        "seed": seed,
        "count": count,
        "generator_version": GENERATOR_VERSION,
        "data_files": {name: normalized_sha256((data / name).read_bytes()) for name in DATA_FILES},
        "corpus_files": {name: normalized_sha256(content) for name, content in files.items()},
    }
    files["manifest.json"] = _json_bytes(manifest)

    out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    for name, content in files.items():
        path = out_dir / name
        path.write_bytes(content)  # bytes: no newline translation on Windows
        paths.append(path)
    return paths


def main(argv: list[str] | None = None, root: Path = CORPUS_ROOT) -> None:
    parser = argparse.ArgumentParser(description="Save a corpus of synthetic listings.")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--count", type=int, required=True)
    parser.add_argument("--overwrite", action="store_true", help="replace the files of an existing corpus")
    args = parser.parse_args(argv)

    out_dir = Path(root) / f"seed-{args.seed}"
    for path in write_corpus(out_dir, args.seed, args.count, load_sources(), load_street_points(), overwrite=args.overwrite):
        print(f"written: {path} ({path.stat().st_size:,} bytes)")


if __name__ == "__main__":
    main()
