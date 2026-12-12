"""Valuation step 1.5: a CSV per ticker for checking a valuation report by hand.

One row per fiscal year: the inputs as reported (USD, unscaled), the 10-K
they came from, the price used, then market cap, FCF, EV and the three
multiples as spreadsheet FORMULAS over those inputs. Beside each formula sits
the value the report computed. Open the CSV in a spreadsheet: where the two
columns agree, the report's arithmetic is confirmed independently of the
code. Where the report shows nothing, the gaps at the bottom say why.

Calls SEC (companyfacts, sends EDGAR_USER_AGENT) and Yahoo. No LLM.

    uv run python -m scripts.build_valuation_check_sheet MSFT AVGO --as-of 2025-12-01
"""

from __future__ import annotations

import argparse
import asyncio
import csv
from datetime import date
from pathlib import Path

from app.shared.config import load_env, require_env
from app.trading.domain.financial_facts import AnnualFacts, Fact
from app.trading.domain.price_point import PricePoint
from app.trading.domain.valuation import MultipleName, ValuationReport

COLUMNS = [
    "row",
    "fiscal_year_end",
    "10k_accession",
    "10k_filed",
    "price_date",
    "price",
    "shares",
    "shares_accession",
    "operating_cash_flow",
    "capital_expenditure",
    "operating_income",
    "net_income",
    "total_debt",
    "cash",
    "market_cap",
    "fcf",
    "enterprise_value",
    "fcf_yield",
    "ev_ebit",
    "pe",
    "report_fcf_yield",
    "report_ev_ebit",
    "report_pe",
]
FORMULAS = {
    "market_cap": "{price}*{shares}",
    "fcf": "{operating_cash_flow}-{capital_expenditure}",
    "enterprise_value": "{market_cap}+{total_debt}-{cash}",
    "fcf_yield": "{fcf}/{market_cap}",
    "ev_ebit": "{enterprise_value}/{operating_income}",
    "pe": "{market_cap}/{net_income}",
}
REPORT_COLUMNS = {
    "report_fcf_yield": MultipleName.FCF_YIELD,
    "report_ev_ebit": MultipleName.EV_EBIT,
    "report_pe": MultipleName.PE,
}
FIGURES = [
    "operating_cash_flow",
    "capital_expenditure",
    "operating_income",
    "net_income",
    "total_debt",
    "cash",
]


def check_sheet_rows(report: ValuationReport) -> list[list[str]]:
    """Header, one row per fiscal year (current first), then the report's
    medians, bands and gaps for reference."""
    rows = [COLUMNS]
    by_name = {m.name: m for m in report.multiples}
    for i, year in enumerate(report.years):
        current = i == 0
        price = report.price if current else report.year_prices.get(year.period_end)
        shares = report.shares if current else year.shares_outstanding
        computed = {
            col: by_name[name].current if current else by_name[name].history[year.period_end]
            for col, name in REPORT_COLUMNS.items()
        }
        rows.append(
            _year_row(
                len(rows) + 1, "current" if current else "past", year, price, shares, computed
            )
        )
    rows += [[], ["multiple", "median of past years", "band"]]
    rows += [[str(m.name), _num(m.median), m.band or ""] for m in report.multiples]
    rows += [["overall band", "", report.band or ""], [], ["gaps"], *([g] for g in report.gaps)]
    return rows


def _year_row(
    line: int,
    label: str,
    year: AnnualFacts,
    price: PricePoint | None,
    shares: Fact | None,
    computed: dict[str, float | None],
) -> list[str]:
    cells = {
        "row": label,
        "fiscal_year_end": str(year.period_end),
        "10k_accession": year.accession,
        "10k_filed": str(year.filed),
        "price_date": str(price.traded) if price else "",
        "price": _num(price.close if price else None),
        "shares": _num(shares.value if shares else None),
        "shares_accession": shares.accession if shares else "",
        **{f: _num(getattr(year, f).value if getattr(year, f) else None) for f in FIGURES},
        **{col: _num(v) for col, v in computed.items()},
    }
    refs = {col: f"{_letter(i)}{line}" for i, col in enumerate(COLUMNS)}
    cells |= {col: "=" + template.format(**refs) for col, template in FORMULAS.items()}
    return [cells[col] for col in COLUMNS]


def _letter(index: int) -> str:
    """0 -> A, 25 -> Z, 26 -> AA."""
    letters = ""
    index += 1
    while index:
        index, rem = divmod(index - 1, 26)
        letters = chr(65 + rem) + letters
    return letters


def _num(value: float | None) -> str:
    return "" if value is None else repr(float(value))


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("tickers", nargs="+")
    parser.add_argument("--as-of", type=date.fromisoformat, default=date.today())
    parser.add_argument("--out-dir", type=Path, default=Path("data/valuation-check"))
    args = parser.parse_args()

    load_env()
    from app.trading.infrastructure.valuation_port import get_valuation_report

    args.out_dir.mkdir(parents=True, exist_ok=True)
    for ticker in args.tickers:
        report = asyncio.run(
            get_valuation_report(ticker.upper(), args.as_of, require_env("EDGAR_USER_AGENT"))
        )
        out = args.out_dir / f"{report.ticker}-{args.as_of}.csv"
        with out.open("w", newline="") as f:
            csv.writer(f).writerows(check_sheet_rows(report))
        print(out)


if __name__ == "__main__":
    main()
