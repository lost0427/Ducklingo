import argparse
import shutil
from pathlib import Path

import uvicorn

from backend.logging_config import configure_logging

ROOT = Path(__file__).resolve().parent


def ensure_config() -> None:
    config = ROOT / "config" / "config.toml"
    if config.exists():
        return
    example = ROOT / "config" / "config.example.toml"
    if example.exists():
        config.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(example, config)
        print("created config/config.toml from config.example.toml")


parser = argparse.ArgumentParser(description="Ducklingo server")
parser.add_argument("--host", default="127.0.0.1")
parser.add_argument("--port", type=int, default=8000)
parser.add_argument(
    "--reload",
    action="store_true",
    help="backend hot reload (Windows: local transcription unavailable, exit may be unclean)",
)
args = parser.parse_args()

if args.reload:
    print("warning: --reload uses the selector event loop; local transcription cannot spawn subprocesses")

ensure_config()
configure_logging()
uvicorn.run("backend.app:app", host=args.host, port=args.port, reload=args.reload, log_level="info")
