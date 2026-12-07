"""Download exactly the 60 cases used in this project (about 220 MB), for a fresh clone.

Reads the committed case list data/selected_cases.json (seed 42, made by scale_selection.py) and fetches only
those case folders from Hugging Face (LLM4Ops/Cloud-OpsBench, MIT), plus index.jsonl, manifest.json and
release.json. index.jsonl holds the answer key: it is used only by evaluate.py / evaluate_agent.py for scoring.

The download is pinned to dataset release v1.0.0 (Hugging Face commit 1a02e543...), the version all results in
results/ were computed on. (Release v1.0.1, published later, has byte-identical files for our 60 cases; the pin
keeps it that way if the dataset changes again.) Pass --revision main to get the latest release instead.

Usage: .venv/bin/python scripts/download_data.py [--revision <commit or branch>]
Re-running is safe: files already present are skipped. If Hugging Face rate-limits you, wait and run it again.
"""
import argparse, json
from pathlib import Path

from huggingface_hub import snapshot_download

ROOT = Path(__file__).resolve().parent.parent
REPO = "LLM4Ops/Cloud-OpsBench"
REVISION_V1_0_0 = "1a02e54329cc82aeef31ff8c4509cc7e68483ef5"   # dataset release v1.0.0


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--revision", default=REVISION_V1_0_0)
    a = ap.parse_args()
    sel = json.loads((ROOT / "data/selected_cases.json").read_text())
    patterns = [f"benchmark/{k}/**" for k in sel["case_keys"]] + ["index.jsonl", "manifest.json", "release.json"]
    dest = ROOT / "data/raw/hf"
    snapshot_download(REPO, repo_type="dataset", revision=a.revision, local_dir=str(dest), allow_patterns=patterns)
    missing = [k for k in sel["case_keys"] if not (dest / "benchmark" / k).is_dir()]
    print(f"{len(sel['case_keys']) - len(missing)}/{len(sel['case_keys'])} cases present"
          + (f"; missing: {missing}" if missing else "") + f"; index.jsonl present: {(dest / 'index.jsonl').exists()}")


if __name__ == "__main__":
    main()
