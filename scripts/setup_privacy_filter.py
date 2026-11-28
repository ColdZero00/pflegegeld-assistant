"""Explicit asset provisioning. No interview/patient data is accepted here."""
import argparse
from hashlib import sha256
from pathlib import Path
import sys
from urllib.request import urlopen


TOKENIZER_URL = "https://openaipublic.blob.core.windows.net/encodings/o200k_base.tiktoken"
TOKENIZER_HASH = "446a9538cb6c348e3516120d7c08b09f57c36495e2acfffe59a5bf8b0cfb1a2d"


def main():
    parser = argparse.ArgumentParser(description="Download the official OpenAI Privacy Filter for local inference.")
    parser.add_argument("--directory", type=Path, default=Path(".models/privacy-filter"))
    parser.add_argument("--revision", default="main", help="Hugging Face checkpoint revision; use a commit SHA to freeze assets.")
    args = parser.parse_args()
    from huggingface_hub import snapshot_download

    target = args.directory.expanduser().resolve()
    snapshot_download(repo_id="openai/privacy-filter", revision=args.revision,
                      allow_patterns=["original/*"], local_dir=str(target))
    checkpoint = target / "original"
    if not (checkpoint / "config.json").is_file() or not any(checkpoint.glob("*.safetensors")):
        raise RuntimeError("The downloaded original checkpoint is incomplete")
    vocabulary = checkpoint / "o200k_base.tiktoken"
    data = vocabulary.read_bytes() if vocabulary.is_file() else b""
    if sha256(data).hexdigest() != TOKENIZER_HASH:
        with urlopen(TOKENIZER_URL, timeout=60) as response:
            data = response.read(8_000_000)
        if sha256(data).hexdigest() != TOKENIZER_HASH:
            raise RuntimeError("Tokenizer checksum mismatch; no tokenizer was installed")
        vocabulary.write_bytes(data)
    print("Local assets provisioned. Set this in your untracked .env:")
    print(f"PRIVACY_FILTER_CHECKPOINT={checkpoint.as_posix()}")
    print("PRIVACY_FILTER_DEVICE=cpu")
    print("Restart the backend. Requests never download missing assets automatically.")


if __name__ == "__main__":
    try:
        main()
    except Exception:
        print("Privacy Filter setup failed. Check connectivity, disk space, and the official checkpoint revision.", file=sys.stderr)
        raise SystemExit(1) from None
