"""Add a daily goal to LOG.md when it is met.

Codeforces is checked through its public API. Links from other sites come from
the form and are not checked, because LeetCode and CodeChef ban scraping.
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
from collections import defaultdict
from datetime import datetime, timedelta, timezone

IST = timezone(timedelta(hours=5, minutes=30))
LOG = "LOG.md"
LEETCODE = re.compile(r"(?:https?://)?(?:www\.)?leetcode\.com/(?:contest/[\w-]+/)?problems/([a-z0-9-]+)", re.I)
CODECHEF = re.compile(r"(?:https?://)?(?:www\.)?codechef\.com/(?:[\w-]+/)*problems/([a-z0-9_]+)", re.I)
OTHER = re.compile(r"(?:https?://)?(?:www\.)?([\w-]+(?:\.[\w-]+)+)/[^\s|()<>\[\]]+", re.I)


def stop(message):
    print(f"::error::{message}")
    sys.exit(1)


def read_link(box, link):
    """Return (site, problem name, clean link) for a pasted problem link."""
    link = link.strip()
    if match := LEETCODE.match(link):
        slug = match.group(1).lower()
        return "LeetCode", slug, f"https://leetcode.com/problems/{slug}/"
    if match := CODECHEF.match(link):
        code = match.group(1).upper()
        return "CodeChef", code, f"https://www.codechef.com/problems/{code}"
    match = OTHER.fullmatch(link)
    if not match or match.group(1).lower() in ("leetcode.com", "codechef.com"):
        stop(f"{box} isn't a problem link. It should look like https://leetcode.com/problems/two-sum/")
    site = match.group(1).lower()
    return site, site, link if link.lower().startswith("http") else f"https://{link}"


def codeforces_accepted(day):
    """Return the day's accepted submissions, oldest first."""
    handle = os.environ["CODEFORCES_HANDLE"]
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
    accepted = [
        s for s in submissions
        if s.get("verdict") == "OK"
        and s.get("testset") != "PRETESTS"
        and datetime.fromtimestamp(s["creationTimeSeconds"], IST).date() == day
    ]
    return sorted(accepted, key=lambda s: s["creationTimeSeconds"])


def codeforces_contest(accepted):
    """Return the problems from a contest with at least 2 solved in it, or []."""
    contests = defaultdict(dict)
    for s in accepted:
        if s["author"]["participantType"] != "PRACTICE":
            contests[s["problem"].get("contestId")].setdefault(s["problem"]["index"], s["problem"])
    return next((list(solved.values()) for solved in contests.values() if len(solved) >= 2), [])


def codeforces_cell(problem):
    name = re.sub(r"([\\`*_\[\]<>|])", r"\\\1", problem["name"])
    contest = problem.get("contestId")
    if not contest:
        return name
    kind = "gym" if contest >= 100000 else "contest"
    return f"[{name}](https://codeforces.com/{kind}/{contest}/problem/{problem['index']})"


def solved_problems(goal, links, day):
    """Check the goal and return its problems as table text."""
    sites = [site for site, _, _ in links]
    cells = [f"[{name}]({link})" for _, name, link in links]
    final_tests = "Solutions from a live contest count after the final tests."

    if goal == "1-1-1":
        if sorted(sites) != ["CodeChef", "LeetCode"]:
            stop("1-1-1 needs one LeetCode link and one CodeChef link.")
        accepted = codeforces_accepted(day)
        if not accepted:
            stop(f"No accepted Codeforces solution found for {day} (India time), so nothing was added. {final_tests}")
        return cells + [codeforces_cell(accepted[0]["problem"])]

    if goal == "LeetCode: 2 medium":
        if sites != ["LeetCode", "LeetCode"]:
            stop("2 medium needs two LeetCode links.")
        return cells

    if goal == "LeetCode: 1 hard":
        if sites != ["LeetCode"]:
            stop("1 hard needs one LeetCode link, with the other box empty.")
        return cells

    if not links or "codeforces.com" in sites:
        problems = codeforces_contest(codeforces_accepted(day))
        if not problems:
            stop(f"No Codeforces contest with 2 accepted problems found for {day} (India time), so nothing was added. "
                 f"{final_tests} For a contest on another site, paste both problem links.")
        return [codeforces_cell(problem) for problem in problems]
    if len(links) != 2 or sites[0] != sites[1]:
        stop("A contest needs two problem links from the same contest. For Codeforces, leave both boxes empty.")
    return cells


def main():
    goal = os.environ["GOAL"]
    links = [
        read_link(box, os.environ[name])
        for box, name in (("Link 1", "LINK1"), ("Link 2", "LINK2"))
        if os.environ[name].strip()
    ]
    if len(set(links)) < len(links):
        stop("Both links are the same problem.")

    now = datetime.now(IST)
    day = now.date()
    if os.environ["DAY"] == "yesterday":
        day -= timedelta(days=1)

    with open(LOG, encoding="utf-8") as log:
        if f"| {day} | {goal} |" in log.read():
            print(f"::notice::{goal} is already in the log for {day}, so nothing was added.")
            return

    solved = ", ".join(solved_problems(goal, links, day))
    with open(LOG, "a", encoding="utf-8") as log:
        log.write(f"| {day} | {goal} | {solved} |\n")

    # GitHub puts a commit on the day in its timestamp, so keep it inside the day it is for.
    when = min(now, datetime.combine(day, datetime.max.time(), IST)).isoformat(timespec="seconds")
    subprocess.run(
        ["git", "commit", "--quiet", "--message", f"Log {day} ({goal})", LOG],
        check=True,
        env={**os.environ, "GIT_AUTHOR_DATE": when, "GIT_COMMITTER_DATE": when},
    )
    print(f"::notice::Added {goal} to the log for {day}.")


if __name__ == "__main__":
    main()
