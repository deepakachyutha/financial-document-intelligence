"""Download the checksum-pinned Microsoft 2023 report used by the built-in demo.

The Docker image runs this so citation links can open the original PDF.
"""

import json
from pathlib import Path

from bootstrap_demo import download


def main() -> None:
    spec = json.loads(Path("configs/sources.json").read_text())["microsoft_2023"]
    print(f"Saved {download(spec, Path('data/raw'))}")


if __name__ == "__main__":
    main()
