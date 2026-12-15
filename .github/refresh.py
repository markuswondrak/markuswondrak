"""Refresh the profile with the GitHub CLI and the public blog feed."""

import json
import re
import subprocess
import xml.etree.ElementTree as ET
from datetime import datetime, timedelta, timezone
from email.utils import parsedate_to_datetime
from pathlib import Path
from string import Template
from urllib.request import urlopen

ROOT = Path(__file__).resolve().parents[1]
BLOG = "https://markus.wondrax.cloud/"
DAYS = 90
QUERY = """
query($from: DateTime!, $to: DateTime!) {
  user(login: "markuswondrak") {
    contributionsCollection(from: $from, to: $to) {
      contributionCalendar { weeks { contributionDays { date contributionCount } } }
      commitContributionsByRepository(maxRepositories: 100) { repository { isPrivate } }
    }
  }
  search(query: "repo:github/spec-kit is:pr author:markuswondrak is:merged", type: ISSUE) {
    issueCount
  }
}
"""


def activity(today):
    start = today - timedelta(days=DAYS - 1)
    response = subprocess.check_output(
        ["gh", "api", "graphql", "-f", f"query={QUERY}",
         "-f", f"from={start}T00:00:00Z", "-f", f"to={today}T23:59:59Z"],
        timeout=45,
    )
    data = json.loads(response)["data"]
    collection = data["user"]["contributionsCollection"]
    counts = {
        day["date"]: day["contributionCount"]
        for week in collection["contributionCalendar"]["weeks"]
        for day in week["contributionDays"]
    }
    # Require a complete window rather than turning missing days into zeroes.
    values = [counts[(start + timedelta(days=i)).isoformat()] for i in range(DAYS)]
    repos = collection["commitContributionsByRepository"]
    public = sum(not entry["repository"]["isPrivate"] for entry in repos)
    merged = data["search"]["issueCount"]
    description = (
        f"{sum(values)} contributions and commits in {public} public repositories "
        f"over 90 days, {merged} merged Spec Kit PRs all time"
    )

    ceiling = max(10, ((max(values) + 9) // 10) * 10)
    points = " ".join(
        f"{64 + 980 * i / (DAYS - 1):.1f},{218 - 150 * count / ceiling:.1f}"
        for i, count in enumerate(values)
    )
    template = Template((ROOT / ".github/scope.svg.in").read_text())
    svg = template.substitute(
        description=description, start=start, end=today, points=points,
        ceiling=ceiling, middle=ceiling // 2, total=sum(values), merged=merged, repos=public,
    )
    return svg, f"![{description}](assets/activity.svg)"


def articles(feed):
    entries = []
    for item in ET.fromstring(feed).findall("./channel/item"):
        url = item.findtext("link", "").strip()
        title = " ".join(item.findtext("title", "").split())
        if not title or not re.fullmatch(re.escape(BLOG) + r"articles/[\w.-]+\.html", url):
            continue
        published = parsedate_to_datetime(item.findtext("pubDate"))
        title = re.sub(r"([\\\[\]`*_<>])", r"\\\1", title)
        entries.append((published, f"- [{title}]({url}) · {published:%b %Y}"))
    if not entries:
        raise ValueError("No articles in the feed; keeping the existing profile")
    return "\n".join(line for _, line in sorted(entries, reverse=True)[:3])


def replace_section(text, name, content):
    start, end = f"<!-- {name}:start -->", f"<!-- {name}:end -->"
    if text.count(start) != 1 or text.count(end) != 1 or text.index(start) > text.index(end):
        raise ValueError(f"Invalid README markers for {name}")
    return text.split(start)[0] + f"{start}\n{content}\n{end}" + text.split(end)[1]


def main():
    svg, image = activity(datetime.now(timezone.utc).date())
    with urlopen(BLOG + "feed.xml", timeout=20) as response:
        posts = articles(response.read())
    readme = ROOT / "README.md"
    text = replace_section(readme.read_text(), "activity", image)
    text = replace_section(text, "articles", posts)
    (ROOT / "assets/activity.svg").write_text(svg)
    readme.write_text(text)


if __name__ == "__main__":
    main()
