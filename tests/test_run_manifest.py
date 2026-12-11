"""Unit tests for the run manifest, with a fake git and temporary directories. No model, no network."""

import json
import re
from datetime import datetime
from types import SimpleNamespace

import pytest

import embeddings
import explain
import relax
import run_manifest as rm
import search
import understand
from ingest import normalized_sha256

NOW = datetime(2026, 12, 11, 18, 0, 0)
COMMIT = "a1864a7" + "0" * 33
OTHER_COMMIT = "b2975b8" + "1" * 33


def fake_git(commit: str | None = COMMIT, status: str = "", fails: bool = False, missing: bool = False):
    """A stand-in for subprocess.run: answers "git rev-parse HEAD" and "git status --porcelain"."""

    def run(command, **options):
        if missing:
            raise FileNotFoundError("git")
        if fails:
            return SimpleNamespace(returncode=128, stdout="")
        return SimpleNamespace(returncode=0, stdout=(commit + "\n") if command[1] == "rev-parse" else status)

    return run


CLEAN = {"commit": COMMIT, "uncommitted_changes": False, "uncommitted_files": []}

# --- the state of git ---


def test_a_clean_tree_gives_the_commit_and_no_uncommitted_files(tmp_path):
    assert rm.git_state(tmp_path, run=fake_git()) == CLEAN


def test_uncommitted_and_untracked_files_are_named(tmp_path):
    state = rm.git_state(tmp_path, run=fake_git(status=" M embeddings.py\n?? results/new.json\nM  docs/build-log.md\n"))
    assert state["commit"] == COMMIT
    assert state["uncommitted_changes"] is True
    assert state["uncommitted_files"] == ["embeddings.py", "results/new.json", "docs/build-log.md"]


@pytest.mark.parametrize("broken", [{"fails": True}, {"missing": True}])
def test_when_git_cannot_answer_the_state_is_unknown_never_clean(tmp_path, broken):
    assert rm.git_state(tmp_path, run=fake_git(**broken)) == {
        "commit": None,
        "uncommitted_changes": None,
        "uncommitted_files": None,
    }


def test_the_real_git_answers_in_the_same_shape():
    state = rm.git_state(rm.ROOT)
    assert set(state) == {"commit", "uncommitted_changes", "uncommitted_files"}
    assert state["commit"] is None or re.fullmatch(r"[0-9a-f]{40}", state["commit"])


# --- the manifest ---


def test_the_manifest_holds_when_which_code_and_which_configuration():
    manifest = rm.build("retrieval-eval", NOW, CLEAN, {"neutral_query": None, "ks": [3, 5, 10]}, None)
    assert manifest == {
        "manifest_version": rm.MANIFEST_VERSION,
        "kind": "retrieval-eval",
        "run_at": "2026-12-11T18:00:00",
        "git": CLEAN,
        "configuration": {"neutral_query": None, "ks": [3, 5, 10]},
        "previous_run": None,
        "changes_since_previous_run": ["no previous run of this kind"],
    }


def previous(configuration: dict, git: dict = CLEAN, name: str = "results/earlier.json") -> dict:
    return {"name": name, "manifest": rm.build("retrieval-eval", NOW, git, configuration, None)}


def test_the_manifest_points_to_the_previous_run_and_lists_what_changed():
    before = previous({"neutral_query": None, "similarity_weight": 0.5, "index_sha256": "a" * 64})
    manifest = rm.build(
        "retrieval-eval",
        NOW,
        {**CLEAN, "commit": OTHER_COMMIT},
        {"neutral_query": "דירה", "similarity_weight": 0.5, "index_sha256": "b" * 64},
        before,
    )
    assert manifest["previous_run"] == "results/earlier.json"
    assert manifest["changes_since_previous_run"] == [
        "git commit: a1864a700000 -> b2975b811111",
        'neutral_query: null -> "דירה"',
        'index_sha256: "aaaaaaaaaaaa…" -> "bbbbbbbbbbbb…"',
    ]


def test_nothing_changed_is_said_in_words():
    configuration = {"neutral_query": None}
    manifest = rm.build("retrieval-eval", NOW, CLEAN, configuration, previous(configuration))
    assert manifest["changes_since_previous_run"] == ["nothing: the same commit and the same configuration"]


def test_a_setting_that_only_one_of_the_two_runs_has_is_listed():
    manifest = rm.build("retrieval-eval", NOW, CLEAN, {"ks": [3, 5, 10]}, previous({"k": 5}))
    assert manifest["changes_since_previous_run"] == ["k: 5 -> not recorded", "ks: not recorded -> [3, 5, 10]"]


def test_uncommitted_files_are_listed_because_the_commit_alone_does_not_name_the_code():
    dirty = {"commit": COMMIT, "uncommitted_changes": True, "uncommitted_files": ["embeddings.py", "eval_retrieval.py"]}
    configuration = {"neutral_query": None}
    manifest = rm.build("retrieval-eval", NOW, dirty, configuration, previous(configuration))
    assert manifest["changes_since_previous_run"] == [
        "this run had uncommitted changes: embeddings.py, eval_retrieval.py",
    ]
    earlier_dirty = rm.build("retrieval-eval", NOW, CLEAN, configuration, previous(configuration, git=dirty))
    assert earlier_dirty["changes_since_previous_run"] == [
        "the previous run had uncommitted changes: embeddings.py, eval_retrieval.py",
    ]


def test_a_previous_run_with_no_manifest_is_pointed_to_and_not_compared():
    manifest = rm.build("retrieval-eval", NOW, CLEAN, {"neutral_query": None}, {"name": "results/old.json", "manifest": None})
    assert manifest["previous_run"] == "results/old.json"
    assert manifest["changes_since_previous_run"] == ["the previous run has no run manifest: nothing is compared"]


def test_an_unknown_git_state_is_said_and_never_read_as_no_change():
    unknown = {"commit": None, "uncommitted_changes": None, "uncommitted_files": None}
    configuration = {"neutral_query": None}
    manifest = rm.build("retrieval-eval", NOW, unknown, configuration, previous(configuration))
    assert manifest["changes_since_previous_run"] == ["git commit: a1864a700000 -> unknown"]


# --- finding the previous run ---


def write_json(path, value) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes((json.dumps(value, ensure_ascii=False) + "\n").encode("utf-8"))


def test_the_previous_result_is_the_latest_file_of_the_same_kind(tmp_path):
    older = rm.build("retrieval-eval", NOW, CLEAN, {"neutral_query": None}, None)
    newer = rm.build("retrieval-eval", NOW, CLEAN, {"neutral_query": "דירה"}, None)
    write_json(tmp_path / "2026-12-10_221818_retrieval-eval_e5.json", {"run_manifest": older})
    write_json(tmp_path / "2026-12-11_154010_retrieval-eval_e5.json", {"run_manifest": newer})
    write_json(tmp_path / "2026-12-11_170000_extractor-3.json", {"score": 1})  # another kind of run
    # The name is the directory and the file, as it is written in the repo: results/<file>.
    assert rm.latest_result(tmp_path, "*_retrieval-eval_*.json") == {
        "name": f"{tmp_path.name}/2026-12-11_154010_retrieval-eval_e5.json",
        "manifest": newer,
    }


def test_a_result_file_written_before_the_manifest_existed_has_none(tmp_path):
    write_json(tmp_path / "2026-12-10_221818_retrieval-eval_e5.json", {"run_at": "2026-12-10T22:18:18"})
    found = rm.latest_result(tmp_path, "*_retrieval-eval_*.json")
    assert found["manifest"] is None
    assert found["name"].endswith("/2026-12-10_221818_retrieval-eval_e5.json")


def test_no_earlier_result_means_no_previous_run(tmp_path):
    assert rm.latest_result(tmp_path, "*_retrieval-eval_*.json") is None
    assert rm.latest_result(tmp_path / "missing", "*_retrieval-eval_*.json") is None


def test_the_previous_agent_run_is_the_last_line_of_the_run_log(tmp_path):
    log = tmp_path / "runs" / "agent-runs.jsonl"
    assert rm.last_logged(log) is None  # no log yet
    manifest = rm.build("agent-run", NOW, CLEAN, {"fresh": False}, None)
    log.parent.mkdir()
    lines = [{"run_id": "s1:1"}, {"run_id": "s1:2", "run_manifest": manifest}]
    log.write_bytes("".join(json.dumps(line) + "\n" for line in lines).encode("utf-8"))
    assert rm.last_logged(log) == {"name": "s1:2", "manifest": manifest}
    log.write_bytes((json.dumps({"run_id": "old:1"}) + "\n\n").encode("utf-8"))  # a line from before the manifest
    assert rm.last_logged(log) == {"name": "old:1", "manifest": None}


# --- the configuration of this project ---


@pytest.fixture
def data(tmp_path):
    """An ingested directory and an index directory, with made-up bytes."""
    ingested, index = tmp_path / "ingested" / "tiny", tmp_path / "index" / "tiny"
    ingested.mkdir(parents=True)
    index.mkdir(parents=True)
    (ingested / "listings.json").write_bytes(b'[{"listing_id": "a"}]\r\n')
    write_json(ingested / "manifest.json", {"corpus": "tiny", "corpus_listings_sha256": "c" * 64, "listings_sha256": "x"})
    (index / "index.json").write_bytes(b"{}\n")
    (index / "sentence_vectors.npy").write_bytes(b"\x01\x02")
    (index / "text_vectors.npy").write_bytes(b"\x03")
    return ingested, index


def test_the_configuration_names_what_can_change_a_result(data):
    ingested, index = data
    configuration = rm.configuration(ingested, index, language_model="some-model")
    assert configuration == {
        "similarity_variant": embeddings.DEFAULT_VARIANT,
        "similarity_weight": search.SIMILARITY_WEIGHT,
        "neutral_query": None,
        "understand_prompt_version": understand.UNDERSTAND_PROMPT_VERSION,
        "explainer_prompt_version": explain.EXPLAINER_PROMPT_VERSION,
        "relax_prompt_version": relax.RELAX_PROMPT_VERSION,
        "language_model": "some-model",
        "embedding_model": embeddings.E5_MODEL,
        "corpus": "tiny",
        "corpus_listings_sha256": "c" * 64,
        "ingested_listings_sha256": normalized_sha256(b'[{"listing_id": "a"}]\n'),
        "index_sha256": configuration["index_sha256"],
    }
    assert re.fullmatch(r"[0-9a-f]{64}", configuration["index_sha256"])


def test_the_configuration_says_when_a_neutral_query_is_on_and_when_no_language_model_is_used(data):
    ingested, index = data
    configuration = rm.configuration(ingested, index, neutral_query="דירה")
    assert configuration["neutral_query"] == "דירה"
    assert configuration["language_model"] is None


def test_the_index_hash_changes_when_any_of_its_files_changes(data):
    ingested, index = data
    before = rm.configuration(ingested, index)["index_sha256"]
    assert rm.configuration(ingested, index)["index_sha256"] == before
    (index / "text_vectors.npy").write_bytes(b"\x04")
    assert rm.configuration(ingested, index)["index_sha256"] != before


def test_the_ingested_hash_is_of_the_file_as_it_is_now_not_of_what_its_manifest_says(data):
    ingested, index = data
    (ingested / "listings.json").write_bytes(b'[{"listing_id": "b"}]\n')
    assert rm.configuration(ingested, index)["ingested_listings_sha256"] == normalized_sha256(b'[{"listing_id": "b"}]\n')


# --- a manifest as a reader sees it ---


def test_the_manifest_in_words_names_the_commit_the_tree_the_settings_and_the_changes():
    dirty = {"commit": COMMIT, "uncommitted_changes": True, "uncommitted_files": ["embeddings.py"]}
    manifest = rm.build("retrieval-eval", NOW, dirty, {"neutral_query": "דירה", "index_sha256": "b" * 64}, None)
    lines = rm.in_words(manifest)
    assert lines == [
        "run at: 2026-12-11T18:00:00",
        f"git commit: {COMMIT}",
        "uncommitted changes: yes (embeddings.py)",
        'neutral_query: "דירה"',
        f'index_sha256: "{"b" * 64}"',
        "previous run: none",
        "changed since the previous run: no previous run of this kind",
    ]


def test_the_manifest_in_words_says_unknown_when_git_did_not_answer():
    unknown = {"commit": None, "uncommitted_changes": None, "uncommitted_files": None}
    lines = rm.in_words(rm.build("agent-run", NOW, unknown, {}, None))
    assert "git commit: unknown" in lines
    assert "uncommitted changes: unknown" in lines


def test_the_manifest_in_words_of_a_clean_tree():
    assert "uncommitted changes: no" in rm.in_words(rm.build("agent-run", NOW, CLEAN, {}, None))
