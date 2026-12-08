"""Print the API's OpenAPI schema as JSON. Imports the app; never connects to the database."""

import json
import os
import sys

# Settings require a DATABASE_URL, but nothing here connects: the engine is created on first use.
os.environ.setdefault("DATABASE_URL", "postgresql+asyncpg://unused@localhost/unused")

from app.main import app  # noqa: E402  (must follow the environment default above)


def main() -> None:
    json.dump(app.openapi(), sys.stdout, indent=2, sort_keys=True)
    sys.stdout.write("\n")


if __name__ == "__main__":
    main()
