import copy
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path.cwd() / "src"))
from json_atom import apply_delta, revert_delta, validate_delta
from json_atom._utils import json_equal


def matches(f):
    delta = f["delta"]
    try:
        return (
            validate_delta(delta).valid
            and json_equal(apply_delta(copy.deepcopy(f["source"]), delta), f["target"])
            and (
                f["level"] != 2
                or json_equal(
                    revert_delta(copy.deepcopy(f["target"]), delta), f["source"]
                )
            )
        )
    except Exception:
        return False


if __name__ == "__main__":
    failed = [name for name, f in json.load(sys.stdin).items() if not matches(f)]
    print(json.dumps(failed))
    if "--require" in sys.argv and failed:
        sys.exit(1)
