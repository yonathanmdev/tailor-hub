"""Gate the deployable artifact on GitHub's PR record for this main push."""
import json
import os
import sys


def is_merged(pulls, repository, commit):
    return any(
        pr["merged_at"] and pr["base"]["ref"] == "main"
        and pr["base"]["repo"]["full_name"] == repository
        and pr["merge_commit_sha"] == commit
        for pr in pulls
    )


if __name__ == "__main__":
    if is_merged(json.load(sys.stdin), os.environ["GITHUB_REPOSITORY"], os.environ["GITHUB_SHA"]):
        print("approved=true")
    else:
        print("No matching merged PR. This push will not deploy.", file=sys.stderr)
