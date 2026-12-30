import argparse
from datetime import date
from collections import Counter
from .fetcher import fetch_trending
from .storage import (
    init_db, save_repos, get_snapshot, get_previous_snapshot_date,
    get_weekly_reference_date
)
from .compare import compare_snapshots, summarize_changes
from .report import write_report, check_owner_avatar


def make_section(current, previous, previous_date):
    if not previous:
        return {
            "previous_date": previous_date,
            "changes": [],
            "summary": {"counts": {}},
            "note": "首次运行或缺少对应历史快照，当前仅建立基线；后续运行即可比较。"
        }
    changes = compare_snapshots(current, previous)
    return {
        "previous_date": previous_date,
        "changes": changes,
        "summary": summarize_changes(changes)
    }


def main():
    parser = argparse.ArgumentParser(description="GitHub Trending daily/weekly visual report agent")
    parser.add_argument("--date", default=date.today().isoformat(), help="snapshot date YYYY-MM-DD")
    parser.add_argument(
        "--check-avatar",
        metavar="GITHUB_OWNER",
        help="only test downloading one GitHub user/org avatar, e.g. octocat",
    )
    args = parser.parse_args()

    if args.check_avatar:
        import json
        path, diagnostic = check_owner_avatar(args.check_avatar.strip())
        print(json.dumps(diagnostic, ensure_ascii=False, indent=2))
        if path:
            print(f"[avatar-check] SUCCESS: {path}")
            return
        raise SystemExit("[avatar-check] FAILED: inspect the diagnostic output above.")
    run_date = date.fromisoformat(args.date)
    date_text = run_date.isoformat()

    init_db()
    for period in ("daily", "weekly"):
        repos = fetch_trending(period=period, snapshot_date=run_date)
        save_repos(repos)
        print(f"[{period}] fetched and saved {len(repos)} repositories")

    payload = {
        "date": date_text,
        "source": "GitHub Trending",
        "scope": "all languages",
    }

    for period in ("daily", "weekly"):
        current = get_snapshot(date_text, period)
        if period == "daily":
            previous_date = get_previous_snapshot_date(date_text, period)
        else:
            previous_date = get_weekly_reference_date(date_text)
        previous = get_snapshot(previous_date, period) if previous_date else []
        payload[period] = {
            "current_count": len(current),
            "repos": current,
            "language_distribution": dict(Counter(row.get("language") or "Unknown" for row in current)),
            **make_section(current, previous, previous_date),
        }

    md_path, json_path, html_path = write_report(date_text, payload)
    print(f"HTML report:     {html_path}")
    print(f"Markdown report: {md_path}")
    print(f"JSON data:       {json_path}")


if __name__ == "__main__":
    main()
