"""Download the Piper voices for the fully local profile (German + English, ~60 MB each).

Usage (repo root):  backend\\.venv\\Scripts\\python.exe scripts/setup_piper_voices.py --directory .models/piper
"""
import argparse
from pathlib import Path
import sys
import urllib.request

BASE = "https://huggingface.co/rhasspy/piper-voices/resolve/main/"
VOICES = {
    "de": "de/de_DE/thorsten/medium/de_DE-thorsten-medium.onnx",
    "en": "en/en_US/lessac/medium/en_US-lessac-medium.onnx",
}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--directory", type=Path, default=Path(".models/piper"))
    args = parser.parse_args()
    directory = args.directory.expanduser().resolve()
    directory.mkdir(parents=True, exist_ok=True)
    for lang, remote in VOICES.items():
        for suffix in ("", ".json"):
            target = directory / (Path(remote).name + suffix)
            if target.is_file() and target.stat().st_size > 0:
                continue
            print(f"Downloading {target.name} ...")
            urllib.request.urlretrieve(BASE + remote + suffix, target)
    print("Piper voices ready. These lines belong in your untracked .env:")
    for lang, remote in VOICES.items():
        print(f"PIPER_VOICE_{lang.upper()}={(directory / Path(remote).name).as_posix()}")


if __name__ == "__main__":
    try:
        main()
    except Exception as error:  # noqa: BLE001
        print(f"Piper voice setup failed: {type(error).__name__}. Check connectivity and disk space.", file=sys.stderr)
        raise SystemExit(1) from None
