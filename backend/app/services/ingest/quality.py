"""The data-quality report: per-file cleaning counts plus checks across files."""

import polars as pl


def build_report(frames: dict[str, pl.DataFrame], reports: dict[str, dict]) -> dict:
    for kind, report in reports.items():
        frame = frames[kind]
        if "amount" in frame.columns:
            report["negative_amounts"] = int((frame["amount"] < 0).sum())

    # accounts used in transactions but absent from the chart (needs a COA file to say)
    unmapped = None
    if "coa" in frames:
        known = frames["coa"]["gl_account"].implode()
        unmapped = {}
        for kind in ("gl_lines", "expenses"):
            if kind in frames:
                accounts = frames[kind]["gl_account"].drop_nulls()
                unmapped[kind] = sorted(accounts.filter(~accounts.is_in(known)).unique().to_list())
    return {"files": reports, "unmapped_gl_accounts": unmapped}
