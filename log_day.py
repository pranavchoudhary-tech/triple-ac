"""Add one day to LOG.md when LeetCode, Codeforces and CodeChef are all done.

The LeetCode and CodeChef links come from the form, because both sites ban
scraping in their terms. Codeforces is checked through its public API.
"""
import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
LOG = "LOG.md"
LEETCODE = re.compile(r"(?:https?://)?(?:www\.)?leetcode\.com/(?:contest/[\w-]+/)?problems/([a-z0-9-]+)", re.I)
CODECHEF = re.compile(r"(?:https?://)?(?:www\.)?codechef\.com/(?:[\w-]+/)*problems/([a-z0-9_]+)", re.I)


def stop(message):
    print(f"::error::{message}")
    sys.exit(1)


def problem_id(pattern, link, example):
    match = pattern.match(link.strip())
    if not match:
        stop(f"Please paste a problem link like {example}")
    return match.group(1)


def codeforces_solve(handle, day):
    """Return the first accepted submission of the day, or None."""
    query = urllib.parse.urlencode({"handle": handle, "from": 1, "count": 200})
    request = urllib.request.Request(
        f"https://codeforces.com/api/user.status?{query}",
        headers={"User-Agent": "daily-solve-log/1.0"},
    )
    for wait in (5, 15, 0):
        try:
            with urllib.request.urlopen(request, timeout=30) as response:
                submissions = json.load(response)["result"]
            break
        except (OSError, ValueError, KeyError) as error:
            if isinstance(error, urllib.error.HTTPError) and error.code == 400:
                stop(f"Codeforces can't find the user {handle}. Update CODEFORCES_HANDLE in the workflow file.")
            reason = error
            time.sleep(wait)
    else:
        stop(f"Codeforces didn't answer ({reason}). Nothing was added, so try again in a few minutes.")

    # During a contest, "OK" on PRETESTS can still fail the final tests.
    solved = [
        s for s in submissions
        if s.get("verdict") == "OK"
        and s.get("testset") != "PRETESTS"
        and datetime.fromtimestamp(s["creationTimeSeconds"], IST).date() == day
    ]
    return min(solved, key=lambda s: s["creationTimeSeconds"], default=None)


def codeforces_cell(problem):
    name = re.sub(r"([\\`*_\[\]<>|])", r"\\\1", problem["name"])
    contest = problem.get("contestId")
    if not contest:
        return name
    kind = "gym" if contest >= 100000 else "contest"
    return f"[{name}](https://codeforces.com/{kind}/{contest}/problem/{problem['index']})"


def main():
    leetcode = problem_id(LEETCODE, os.environ["LEETCODE"], "https://leetcode.com/problems/two-sum/").lower()
    codechef = problem_id(CODECHEF, os.environ["CODECHEF"], "https://www.codechef.com/problems/FLOW001").upper()

    now = datetime.now(IST)
    day = now.date()
    if os.environ["DAY"] == "yesterday":
        day -= timedelta(days=1)

    with open(LOG, encoding="utf-8") as log:
        if f"| {day} |" in log.read():
            print(f"::notice::{day} is already in the log, so nothing was added.")
            return

    solve = codeforces_solve(os.environ["CODEFORCES_HANDLE"], day)
    if not solve:
        stop(f"No accepted Codeforces solution found for {day} (India time), so nothing was added. "
             "Solutions from a live contest count after the final tests.")

    with open(LOG, "a", encoding="utf-8") as log:
        log.write(
            f"| {day} "
            f"| [{leetcode}](https://leetcode.com/problems/{leetcode}/) "
            f"| {codeforces_cell(solve['problem'])} "
            f"| [{codechef}](https://www.codechef.com/problems/{codechef}) |\n"
        )

    # GitHub puts a commit on the day in its timestamp, so keep it inside the day it is for.
    when = min(now, datetime.combine(day, datetime.max.time(), IST)).isoformat(timespec="seconds")
    subprocess.run(
        ["git", "commit", "--quiet", "--message", f"Log {day}", LOG],
        check=True,
        env={**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when},
    )
    print(f"::notice::Added {day} to the log.")


if __name__ == "__main__":
    main()
