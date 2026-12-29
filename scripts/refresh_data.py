"""Archive a new vintage of every series whose history is restated."""

import logging
import sys
from datetime import date

from canmacro.config import load_config
from canmacro.data import loaders


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    done: set[str] = set()
    for spec in load_config().series.series.values():
        if spec.vintage_dir and spec.vintage_dir not in done:
            done.add(spec.vintage_dir)
            print(loaders.refresh_vintage(spec, date.today()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
