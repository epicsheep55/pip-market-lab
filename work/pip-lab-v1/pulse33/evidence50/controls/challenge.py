"""Fictional notices only. The caller supplies the sealed parser and the age filter."""


def proof(parse, filter_items):
    seen = "2028-03-09T00:10:00Z"
    checks = 0
    def check(ok):
        nonlocal checks
        if not ok:
            raise ValueError("publication-date challenge failed")
        checks += 1

    def notice(code, day, title="Monetary notice example"):
        link = "https://www.federalreserve.gov/newsevents/pressreleases/fiction"+code+".htm"
        return f"<item><title>{title}</title><link>{link}</link><pubDate>{day}</pubDate></item>"

    def run(expected, *rows):
        source = ("<rss><channel>"+"".join(rows)+"</channel></rss>").encode()
        parsed = parse("fed", source, seen)
        filtered = filter_items(parsed)
        check(type(filtered["accepted"]) is int and filtered["accepted"] == expected)
        check(type(filtered["items"]) is int and type(filtered["counts"]) is dict)
        check(type(filtered["records"]) is list and len(filtered["records"]) == expected and all(
            record["available_utc"] == seen for record in filtered["records"]))
        check(expected > 0 or filtered["latest_date"] is None)
        return parsed, filtered

    day7 = notice("a", "2028-03-02")
    day8 = notice("b", "2028-03-01")
    native7 = notice("c", "2028-03-02T00:05:00+14:00")
    native8 = notice("d", "2028-03-01T23:55:00-12:00")
    parsed, result = run(1, day7)
    check(parsed["items"][0]["published_utc"] is None and result["latest_date"] == "2028-03-02")
    run(0, day8)
    parsed, _ = run(1, native7)
    check(parsed["items"][0]["published_utc"] == "2028-03-01T10:05:00Z")
    parsed, _ = run(0, native8)
    check(parsed["items"][0]["published_utc"] == "2028-03-02T11:55:00Z")
    _, mixed = run(2, day7, day8, native7, native8)
    check(mixed["items"] == 4 and mixed["latest_date"] == "2028-03-02")
    run(1, notice("e", seen))
    parsed, _ = run(0, notice("e", "2028-03-09T00:10:01Z"))
    check(parsed["rejected"] == {"future": 1})
    parsed, _ = run(0, notice("e", "2028-03-09").replace("<pubDate>2028-03-09</pubDate>", ""))
    check(parsed["rejected"] == {"missing_or_ambiguous_date": 1})
    parsed, _ = run(0, day7, notice("a", "2028-03-08"))
    check(parsed["rejected"] == {"conflict": 2})
    parsed, _ = run(1, day7, day7)
    check(parsed["duplicates"] == 1)
    # Edits with the same coarse projection cannot be detected as revisions.
    parsed, _ = run(1, day7, notice("a", "2028-03-02", "Monetary notice revised wording"))
    check(parsed["duplicates"] == 1)
    stale = notice("f", "2028-02-20", "Monetary policy decision")
    minutes = notice("g", "2028-03-08", "Minutes of the February 20 meeting")
    calendar = notice("h", "2028-03-09", "Calendar for an upcoming April meeting")
    parsed, result = run(2, stale, minutes, calendar)
    check([item["topic"] for item in parsed["items"]] == ["policy", "minutes", "calendar"])
    check(result["latest_date"] == "2028-03-09")
    return dict(checks=checks, label="Recent official notices by publication date",
                decision="Use the published calendar date against the receipt's UTC day. "
                         "The usable observation begins at receipt, even for a date-only notice.",
                disproof="The recent minutes concern an older meeting. The newest calendar describes a "
                         "future meeting. Neither establishes a new policy decision.",
                limits="Conflicting dates on a shared link withhold both records. Identical metadata "
                       "can conceal wording changes. Publication recency cannot verify revision history.")
