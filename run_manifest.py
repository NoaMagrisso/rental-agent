"""The run manifest: what a saved result says about the run that made it, so the run can be repeated and reviewed.

    manifest = build("retrieval-eval", datetime.now(), git_state(ROOT), configuration(...), latest_result(...))

A manifest holds: when the run was made; the git commit of the code and whether the working tree
had uncommitted changes (and which files); the configuration, the settings and the hashes of the
data that can change a result; a pointer to the previous run of the same kind; and what changed
since that run. The list of changes is computed here from the two manifests. Nobody writes it by
hand, so it cannot be forgotten.

Two kinds of run carry one: a retrieval measurement (eval_retrieval.py, one manifest in each
results file) and a run of the agent (agent.py, the same manifest on every line of the run log
that the run wrote).

What a manifest cannot say:
- A run is usually made before its commit, so the commit named is the one before the change and
  the tree has uncommitted changes. The files are named; their content is not hashed.
- The index is hashed as the bytes of its files. Whether building it again gives the same bytes
  was not checked.
- Unknown stays unknown: when git does not answer, the commit and the state of the tree are null,
  never "clean".

No model, no network. Only configuration() knows this project; the rest knows nothing about apartments.
"""

import hashlib
import json
import re
import subprocess
from datetime import datetime
from pathlib import Path
from typing import Optional

ROOT = Path(__file__).parent
MANIFEST_VERSION = 1

INDEX_FILES = ("index.json", "sentence_vectors.npy", "text_vectors.npy")  # embeddings.save_index
SHORT_COMMIT = 12  # characters of a hash shown in the list of changes
_SHA256 = re.compile(r"[0-9a-f]{64}")
NOT_RECORDED = "not recorded"


def git_state(root: Path, run=subprocess.run) -> dict:
    """The commit the code is at, and the files that differ from it. Null when git does not answer."""

    def git(*arguments: str) -> Optional[str]:
        try:
            done = run(["git", *arguments], cwd=root, capture_output=True, text=True, encoding="utf-8")
        except OSError:  # git is not installed
            return None
        return done.stdout if done.returncode == 0 else None

    commit = git("rev-parse", "HEAD")
    status = git("status", "--porcelain")
    # A status line is two status letters, a space, and the path.
    files = None if status is None else [line[3:] for line in status.splitlines() if line.strip()]
    return {
        "commit": commit.strip() if commit else None,
        "uncommitted_changes": None if files is None else bool(files),
        "uncommitted_files": files,
    }


def _value(value) -> str:
    """A setting as it is written in the list of changes. A sha256 is cut: its start is enough to tell two apart."""
    if isinstance(value, str) and _SHA256.fullmatch(value):
        value = value[:SHORT_COMMIT] + "…"
    return json.dumps(value, ensure_ascii=False)


def _commit(commit: Optional[str]) -> str:
    return commit[:SHORT_COMMIT] if commit else "unknown"


def changes_since(previous: Optional[dict], git: dict, configuration: dict) -> list[str]:
    """What differs between the previous run and this one: the commit, uncommitted files, and every setting."""
    if previous is None:
        return ["no previous run of this kind"]
    before = previous["manifest"]
    if before is None:
        return ["the previous run has no run manifest: nothing is compared"]

    changes = []
    if before["git"]["commit"] != git["commit"]:
        changes.append(f"git commit: {_commit(before['git']['commit'])} -> {_commit(git['commit'])}")
    old = before["configuration"]
    for key in list(old) + [key for key in configuration if key not in old]:
        was = _value(old[key]) if key in old else NOT_RECORDED
        now = _value(configuration[key]) if key in configuration else NOT_RECORDED
        if was != now:
            changes.append(f"{key}: {was} -> {now}")
    # The commit names the code only when nothing was uncommitted. When something was, say which files.
    for who, state in (("the previous run", before["git"]), ("this run", git)):
        if state["uncommitted_changes"]:
            changes.append(f"{who} had uncommitted changes: {', '.join(state['uncommitted_files'])}")
    return changes or ["nothing: the same commit and the same configuration"]


def build(kind: str, run_at: datetime, git: dict, configuration: dict, previous: Optional[dict]) -> dict:
    """The manifest of one run. previous is what latest_result or last_logged returned: None, or a name and a manifest."""
    return {
        "manifest_version": MANIFEST_VERSION,
        "kind": kind,
        "run_at": run_at.isoformat(timespec="seconds"),
        "git": git,
        "configuration": configuration,
        "previous_run": previous["name"] if previous else None,
        "changes_since_previous_run": changes_since(previous, git, configuration),
    }


def latest_result(results_dir: Path, pattern: str) -> Optional[dict]:
    """The latest saved result of one kind: its name (directory/file) and its manifest. None when there is none.

    Result files start with their date and time, so the last name in order is the latest run.
    A file written before the manifest existed has no manifest: None.
    """
    files = sorted(Path(results_dir).glob(pattern))
    if not files:
        return None
    report = json.loads(files[-1].read_text(encoding="utf-8"))
    return {"name": f"{Path(results_dir).name}/{files[-1].name}", "manifest": report.get("run_manifest")}


def last_logged(log_path: Path) -> Optional[dict]:
    """The last turn in a run log: its run id and its manifest. None when the log does not exist or is empty."""
    log_path = Path(log_path)
    if not log_path.exists():
        return None
    lines = [line for line in log_path.read_text(encoding="utf-8").splitlines() if line.strip()]
    if not lines:
        return None
    record = json.loads(lines[-1])
    return {"name": record["run_id"], "manifest": record.get("run_manifest")}


def index_sha256(index_dir: Path) -> str:
    """One sha256 over the files of a saved index, in a fixed order."""
    digest = hashlib.sha256()
    for name in INDEX_FILES:
        digest.update((Path(index_dir) / name).read_bytes())
    return digest.hexdigest()


def configuration(
    ingested_dir: Path, index_dir: Path, neutral_query: Optional[str] = None, language_model: Optional[str] = None
) -> dict:
    """The settings and the data of this project that can change a result, as they are now.

    The same keys for every kind of run, so two manifests can be compared. A run adds its own keys.
    language_model is None for a run that makes no model request.
    """
    # Imported here: reading a manifest (review_traces.py) needs none of them.
    import embeddings
    import explain
    import relax
    import search
    import understand
    from ingest import normalized_sha256

    ingested_dir = Path(ingested_dir)
    ingest_manifest = json.loads((ingested_dir / "manifest.json").read_text(encoding="utf-8"))
    return {
        "similarity_variant": embeddings.DEFAULT_VARIANT,
        "similarity_weight": search.SIMILARITY_WEIGHT,
        "neutral_query": neutral_query,
        "understand_prompt_version": understand.UNDERSTAND_PROMPT_VERSION,
        "explainer_prompt_version": explain.EXPLAINER_PROMPT_VERSION,
        "relax_prompt_version": relax.RELAX_PROMPT_VERSION,
        "language_model": language_model,
        "embedding_model": embeddings.E5_MODEL,
        "corpus": ingest_manifest["corpus"],
        # The corpus the ingest was built from, as the ingest recorded it.
        "corpus_listings_sha256": ingest_manifest["corpus_listings_sha256"],
        # The listings file as it is on disk now, not what its manifest says.
        "ingested_listings_sha256": normalized_sha256((ingested_dir / "listings.json").read_bytes()),
        "index_sha256": index_sha256(index_dir),
    }


def in_words(manifest: dict) -> list[str]:
    """A manifest as lines for a reader: a report, or one run in review_traces.py."""
    git = manifest["git"]
    if git["uncommitted_changes"] is None:
        tree = "unknown"
    elif git["uncommitted_changes"]:
        tree = f"yes ({', '.join(git['uncommitted_files'])})"
    else:
        tree = "no"
    lines = [f"run at: {manifest['run_at']}", f"git commit: {git['commit'] or 'unknown'}", f"uncommitted changes: {tree}"]
    lines += [f"{key}: {json.dumps(value, ensure_ascii=False)}" for key, value in manifest["configuration"].items()]
    lines.append(f"previous run: {manifest['previous_run'] or 'none'}")
    lines.append("changed since the previous run: " + "; ".join(manifest["changes_since_previous_run"]))
    return lines
