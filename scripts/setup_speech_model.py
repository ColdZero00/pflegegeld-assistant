"""Provision local speech assets explicitly, before processing recordings."""
import argparse
from pathlib import Path
import sys


def main():
    parser = argparse.ArgumentParser(description="Download the official multilingual faster-whisper base model.")
    parser.add_argument("--directory", type=Path, default=Path(".models/faster-whisper-base"))
    parser.add_argument("--revision", default="main", help="Hugging Face checkpoint revision; use a commit SHA to freeze assets.")
    args = parser.parse_args()
    from huggingface_hub import snapshot_download

    directory = args.directory.expanduser().resolve()
    snapshot_download(repo_id="Systran/faster-whisper-base", revision=args.revision,
        local_dir=str(directory), allow_patterns=["model.bin", "config.json", "tokenizer.json", "preprocessor_config.json", "vocabulary.*"])
    if not all((directory / name).is_file() for name in ("model.bin", "config.json", "tokenizer.json")):
        raise RuntimeError("Incomplete local speech checkpoint")
    print("Local speech assets provisioned. Set these in your untracked .env:")
    print(f"SPEECH_MODEL_PATH={directory.as_posix()}")
    print("SPEECH_DEVICE=cpu")
    print("Restart the backend. Requests never download missing speech assets.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Speech model setup failed. Check connectivity, disk space and the official checkpoint revision.", file=sys.stderr)
        raise SystemExit(1) from None
