def compare_snapshots(current, previous):
    old = {row["full_name"]: row for row in previous}
    new = {row["full_name"]: row for row in current}
    changes = []

    for name, cur in new.items():
        if name not in old:
            changes.append({
                "full_name": name, "status": "NEW", "rank": cur["rank"],
                "previous_rank": None, "rank_change": None, "current": cur
            })
        else:
            prev = old[name]
            delta = prev["rank"] - cur["rank"]  # positive means rank improved
            status = "UP" if delta > 0 else "DOWN" if delta < 0 else "STABLE"
            changes.append({
                "full_name": name, "status": status, "rank": cur["rank"],
                "previous_rank": prev["rank"], "rank_change": delta, "current": cur
            })

    for name, prev in old.items():
        if name not in new:
            changes.append({
                "full_name": name, "status": "OUT", "rank": None,
                "previous_rank": prev["rank"], "rank_change": None, "current": prev
            })

    order = {"NEW": 0, "UP": 1, "STABLE": 2, "DOWN": 3, "OUT": 4}
    return sorted(changes, key=lambda x: (order[x["status"]], x["rank"] or 9999))

def summarize_changes(changes):
    counts = {key: 0 for key in ("NEW", "UP", "STABLE", "DOWN", "OUT")}
    for item in changes:
        counts[item["status"]] += 1
    rising = sorted(
        (x for x in changes if x["status"] == "UP"),
        key=lambda x: x["rank_change"], reverse=True
    )
    return {
        "counts": counts,
        "new": [x for x in changes if x["status"] == "NEW"],
        "rising": rising,
        "falling": [x for x in changes if x["status"] == "DOWN"],
        "out": [x for x in changes if x["status"] == "OUT"],
        "stable": [x for x in changes if x["status"] == "STABLE"],
    }
