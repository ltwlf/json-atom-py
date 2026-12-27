"""Only signed, tested, root uv dev patch bumps. Never execute a PR."""

import base64
import json
import os
import re
import subprocess
import tomllib

REPO = "ltwlf/json-atom-py"
BOT = 49699333
TOOLS = {"pytest", "pytest-cov", "mypy", "ruff", "pydantic"}
VERSION = re.compile(r"([a-z-]+)(>=|==)(0|[1-9]\d*)\.(0|[1-9]\d*)(?:\.(0|[1-9]\d*))?", re.ASCII)


def patch(before, after):
    old, new = map(tomllib.loads, (before, after))
    a = old["dependency-groups"].pop("dev")
    b = new["dependency-groups"].pop("dev")
    if (
        json.dumps(old, sort_keys=True) != json.dumps(new, sort_keys=True)
        or not isinstance(a, list)
        or not isinstance(b, list)
        or a == b
        or len(a) != len(b)
    ):
        return False
    for x, y in zip(a, b, strict=True):
        if x == y:
            continue
        if not isinstance(x, str) or not isinstance(y, str):
            return False
        left, right = VERSION.fullmatch(x), VERSION.fullmatch(y)
        if (
            not left
            or not right
            or left[1] not in TOOLS
            or left.groups()[:4] != right.groups()[:4]
            or int(left[5] or 0) >= int(right[5] or 0)
        ):
            return False
    return True


def manifest(sha):
    obj = api(f"contents/pyproject.toml?ref={sha}")
    return base64.b64decode(obj["content"]).decode()


def api(path, *args):
    return json.loads(subprocess.check_output(["gh", "api", f"repos/{REPO}/{path}", *args], timeout=30))


def candidate(pr):
    return (
        pr["state"] == "open"
        and not pr["draft"]
        and pr["user"]["id"] == BOT
        and pr["base"]["ref"] == "main"
        and pr["base"]["repo"]["full_name"] == REPO
        and (pr["head"]["repo"] or {}).get("id") == pr["base"]["repo"]["id"]
        and pr["head"]["ref"].startswith("dependabot/uv/")
    )


def review_and_checks_clear(number, head):
    query = """
    query($number: Int!) {
      repository(owner: "ltwlf", name: "json-atom-py") {
        pullRequest(number: $number) {
          headRefOid reviewDecision
          reviewThreads(first: 100) { nodes { isResolved } pageInfo { hasNextPage } }
          commits(last: 1) { nodes { commit { oid statusCheckRollup { state } } } }
        }
      }
    }
    """
    raw = subprocess.check_output(
        ["gh", "api", "graphql", "-f", f"query={query}", "-F", f"number={number}"], timeout=30
    )
    response = json.loads(raw)
    if response.get("errors"):
        return False
    pr = response["data"]["repository"]["pullRequest"]
    commit = pr["commits"]["nodes"][0]["commit"]
    threads = pr["reviewThreads"]
    return (
        pr["headRefOid"] == commit["oid"] == head
        and (commit["statusCheckRollup"] or {}).get("state") == "SUCCESS"
        and pr["reviewDecision"] in (None, "APPROVED")
        and not threads["pageInfo"]["hasNextPage"]
        and all(t["isResolved"] for t in threads["nodes"])
    )


def ready(number, head):
    p = api(f"pulls/{number}")
    if (
        not candidate(p)
        or p["head"]["sha"] != head
        or p["commits"] != 1
        or p["changed_files"] != 1
        or p["mergeable_state"] != "clean"
        or p["mergeable"] is not True
    ):
        return False
    if any(label["name"].lower() in {"hold", "no-automerge", "human-only", "no-ai"} for label in p["labels"]):
        return False
    c = api(f"commits/{head}")
    base = p["base"]["sha"]
    if (
        c["sha"] != head
        or (c["author"] or {}).get("id") != BOT
        or not c["commit"]["verification"]["verified"]
        or [a["sha"] for a in c["parents"]] != [base]
    ):
        return False
    if [(f["filename"], f["status"]) for f in c["files"]] != [("pyproject.toml", "modified")] or not patch(
        manifest(base), manifest(head)
    ):
        return False
    runs = api(f"actions/workflows/ci.yml/runs?event=pull_request&head_sha={head}&per_page=1")["workflow_runs"]
    if (
        not runs
        or runs[0]["conclusion"] != "success"
        or runs[0]["head_repository"]["full_name"] != REPO
        or not any(r["number"] == number and r["base"]["sha"] == base for r in runs[0]["pull_requests"])
    ):
        return False
    jobs = api(f"actions/runs/{runs[0]['id']}/jobs")["jobs"]
    if not {"test (3.12)", "test (3.13)"} <= {j["name"] for j in jobs if j["conclusion"] == "success"}:
        return False
    return review_and_checks_clear(number, head) and api("commits/main")["sha"] == base


def main():
    apply = os.environ.get("APPLY") == "true"
    pulls = api("pulls?state=open&base=main&per_page=100")
    print("Open PRs:", len(pulls), "scheduled writes:", apply)
    for p in pulls:
        if not candidate(p):
            continue
        n, head = p["number"], p["head"]["sha"]
        ok = ready(n, head)
        print(n, head, "eligible" if ok else "held")
        if ok and apply and ready(n, head):
            result = api(f"pulls/{n}/merge", "--method", "PUT", "-f", f"sha={head}", "-f", "merge_method=squash")
            if result.get("merged") is not True:
                raise RuntimeError("Merge declined")
            return


if __name__ == "__main__":
    main()
