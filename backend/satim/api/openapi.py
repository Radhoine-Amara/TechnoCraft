"""Export the OpenAPI document for the frontend: ``python -m satim.api.openapi PATH``.

The document depends only on code, never on data or secrets, so it is generated with placeholder
settings and is byte-stable (sorted keys, LF endings).
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

from satim.api.main import create_app
from satim.config import Settings


def render_openapi() -> str:
    app = create_app(Settings(_env_file=None, pan_secret="openapi-export"))
    return json.dumps(app.openapi(), indent=2, sort_keys=True, ensure_ascii=False) + "\n"


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if len(args) != 1:
        print("usage: python -m satim.api.openapi OUTPUT_PATH", file=sys.stderr)
        return 2
    out = Path(args[0])
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_bytes(render_openapi().encode("utf-8"))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
