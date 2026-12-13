# Trading pipeline

Analysts report on a ticker, bull and bear debaters argue over those reports, the Research Manager sums up the debate, a trader proposes a trade, a risk panel scores the risks of that proposal, and the Risk Judge rules on it in a decision memo.

## Language

**Evidence pack**:
The analyst reports a debater, risk persona or judge is given, and the only text they may cite.
_Avoid_: context, corpus, sources

**Grounding check**:
A flag saying a figure, quote or stated direction in model output has no support in the evidence pack. The debate and risk panel record it; synthesis rejects the output.
_Avoid_: guard, verifier, fabrication check

**Decision memo**:
Synthesis's final output for one ticker: a buy, sell or hold verdict, or UNRESOLVED when repeated judgments don't agree.
_Avoid_: memo, report, recommendation

**Transaction proposal**:
The trader's proposed trade for one ticker: a side (buy, sell or no trade), and for a buy its size as a percent of the portfolio, entry reference price, stop-loss and horizon. The trader chooses the side; every number is computed in code from the analyst reports.
_Avoid_: trade plan, order (an order is what step 5 sends to a broker), recommendation

**Manager's ruling**:
The Risk Judge's decision on a transaction proposal: approve it, halve its size, or reject it.
_Avoid_: override, amendment

**Valuation report**:
The analyst report that sets a ticker's current price against its own reported figures and against where those same multiples sat in its past years, ending in a valuation band.
_Avoid_: valuation analysis, fair value, price target

**Valuation band**:
CHEAP, FAIR or EXPENSIVE: where a ticker's current multiples sit relative to its own history. It says nothing about what the business is worth; a ticker whose growth has permanently slowed can be CHEAP and still a poor buy.
_Avoid_: undervalued, overvalued (these imply an estimate of intrinsic value, which nothing here computes)

**Insider report**:
The analyst report of a ticker's insider trades over the 12 months of Form 4s filed up to the analysis date. Facts only: it carries no verdict.
_Avoid_: insider sentiment, insider signal

**Insider trade**:
An open-market purchase or sale of the company's shares by a director or officer, as reported on Form 4. Grants, tax withholding, gifts and option exercises are not insider trades. A filer may report one trade as several rows, one per price bracket; it is still one trade.
_Avoid_: insider activity (it includes everything Form 4 reports)

**Discretionary trade**:
An insider trade not made under a 10b5-1 plan and not undirected: the insider chose when to trade.

**Plan trade**:
An insider trade made under a 10b5-1 plan, set up in advance; its timing is not a fresh decision.

**Undirected trade**:
An insider trade the insider did not decide: the filing says a broker made it without the insider's direction, or that it was automatic, to cover tax on vesting shares.
_Avoid_: involuntary trade, broker trade (tax-cover sales are neither)
_Avoid_: scheduled sale

**Fundamentals report**:
The analyst report trading makes from a fundamentals memo, and the form in which it enters the evidence pack.
_Avoid_: fundamentals memo, fundamentals analysis

**Live run**:
A full run whose `as_of` is the most recent close when it runs: a Saturday run with `as_of` the Friday is live. Only live runs can show whether verdicts beat the benchmark, because no model in it can remember what came next.
_Avoid_: forward run, production run

**Backdated run**:
A full run whose `as_of` is before the most recent close when it runs. Every data source is cut off at `as_of`, but the models may remember what happened after it, so its score is an upper bound, not evidence.
_Avoid_: replay (that is restarting one stage of a run from its checkpoint), backtest

**Track record**:
The log of every finished decision memo, one entry per run, live or backdated. Aborted runs are not in it.
_Avoid_: history, results, performance log

**Benchmark**:
The index fund every decision memo's return is measured against.
_Avoid_: market, index

**Excess return**:
A ticker's return from a decision memo's `as_of` close to the close a horizon later, minus the benchmark's return over the same span. Every verdict has one; a verdict is judged by whether buys' excess returns beat holds', and holds' beat sells'.
_Avoid_: alpha, outperformance, P&L (no trade was made)
