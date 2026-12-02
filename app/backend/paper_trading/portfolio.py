"""Virtual portfolio for paper trading.

Accounting mirrors the backtest engine exactly (same shared cost model in
``backtesting.costs``): full-equity positions, compounding, per-side fees and
adverse slippage. Fed the same prices in the same order, this produces the same
equity curve as ``backtesting.engine.run_backtest`` — see the equivalence test.

Two ways of counting, and why
-----------------------------
The book was born *fractional*: a position is "all of the equity", and a trade's
result is a return applied to that equity. An exchange knows nothing of
fractions — it deals in quantities of an asset. Until M6 that gap did not matter,
because nothing here ever spoke to an exchange.

Rather than convert the whole book and re-bless the golden master, the two live
side by side and the **fill decides which one is used**:

* a fill without ``qty`` (``SimulatedExecutor``) takes the *modelled* path, whose
  arithmetic is untouched, statement for statement, from the version the M5
  window is being measured on. It reproduces bit-for-bit.
* a fill *with* ``qty`` (a real venue) takes the *quantity-backed* path: equity
  is ``cash + qty * price``, and the fee that gets booked is the one the venue
  actually charged, not the modelled rate.

The two are not allowed to drift apart: ``test_portfolio_quantity.py`` feeds the
quantity path a fill carrying exactly what the model would have produced and
asserts both paths agree. That is the same guard that keeps ``slipped_price`` and
``costs.py`` honest.

The reparameterisation is exact, shorts included. At entry with equity ``E``::

    qty  = side * E / entry_fill
    cash = E * (1 - side)          # 0 for a long, 2E for a short

so ``cash + qty * p == E * (1 + side * (p / entry_fill - 1))`` — algebraically
the fractional formula, which is why one can replace the other at all.

Fees the model cannot express
-----------------------------
A venue may charge commission in the asset bought, in the quote currency, or in
a third asset entirely (Binance bills BNB when the account holds it — measured
2026-08-06). The first two are booked exactly. The third cannot be converted
without a price for that asset, so it is accumulated in ``fees_external`` and
deliberately left out of equity: silently ignoring it would overstate results,
and guessing a conversion rate would be worse. See ``docs/`` for the
recommendation to disable BNB fee payment so that backtest and live stay
comparable.
"""

from __future__ import annotations

from dataclasses import dataclass, field, asdict
from typing import Any, Optional

from ..backtesting.costs import apply_fee
from ..backtesting.sizing import rebalance_amount
from .execution import (
    Executor,
    Order,
    SimulatedExecutor,
    closing_order_side,
    opening_order_side,
)


#: Commission billed in one of these is already in the book's own currency.
_QUOTE_LIKE = ("", "USDT", "USD", "BUSD", "USDC", "FDUSD")


@dataclass
class PaperTrade:
    entry_time: str
    exit_time: str
    side: int
    entry_price: float
    exit_price: float
    net_return: float
    exit_reason: str = "signal"


@dataclass
class PaperPortfolio:
    fee_rate: float = 0.001
    slippage: float = 0.0002
    initial_capital: float = 10_000.0

    # mutable state
    realized: float = None            # equity booked on closed trades
    side: int = 0                     # -1 / 0 / +1
    entry_fill: float = 0.0           # entry price after slippage
    entry_equity: float = 0.0         # equity at entry (after entry fee)
    equity_before_entry: float = 0.0  # equity just before entry fee
    entry_time: Optional[str] = None
    last_price: float = 0.0
    trades: list = field(default_factory=list)

    # -- quantity-aware state (M6) --------------------------------------- #
    # Always maintained, but only load-bearing once fills carry real
    # quantities. On the modelled path these are derived for reporting and
    # never feed back into equity, so the legacy arithmetic stays exact.
    qty: float = 0.0                  # signed base-asset units, 0 when flat
    cash: float = 0.0                 # quote currency held
    quantity_backed: bool = False     # True once a venue fill drove the book
    fees_quote: float = 0.0           # commission actually charged, in quote
    fees_external: dict = field(default_factory=dict)  # {asset: amount}, unbooked
    # Third-asset commission (BNB) that WAS charged to cash, because the venue
    # priced it at fill time. Kept per asset so the amounts stay auditable.
    fees_converted: dict = field(default_factory=dict)  # {asset: amount}

    # -- partial exposure (2026-10-30) ----------------------------------- #
    # The book holds ``exposure`` of its equity in the position and the rest in
    # cash, pulled back to ``exposure`` when the share leaves ``± rebalance_band``
    # (docs/KRAKEN_SIZING_RESULTS_2026-10-30.md). At the default 1.0 none of
    # this runs and the book is the full-equity one, bit for bit.
    exposure: float = 1.0
    rebalance_band: Optional[float] = None
    min_rebalance: float = 0.0        # smallest rebalance the venue would take
    rebalances: list = field(default_factory=list)

    def __post_init__(self) -> None:
        if not 0.0 < self.exposure <= 1.0:
            raise ValueError(f"exposure must be in (0, 1], got {self.exposure}")
        if self.realized is None:
            self.realized = self.initial_capital
        if not self.cash:
            self.cash = self.realized
        # Plain attribute, deliberately NOT a dataclass field: ``to_dict`` uses
        # ``asdict`` and this state is persisted to DynamoDB, so the executor
        # must stay out of the serialised book.
        self._executor: Optional[Executor] = None

    # -- execution ------------------------------------------------------- #
    def set_executor(self, executor: Optional[Executor]) -> None:
        """Route fills through ``executor`` (None restores the slippage model).

        This is how a real venue — first Binance's demo network (the former
        4h demo channel), later the live exchange — gets substituted for
        simulation without the accounting below knowing the difference.
        """
        self._executor = executor

    def _fill(self, order_side: int, price: float, time: str,
              order_key: Optional[str] = None,
              quote_budget: Optional[float] = None):
        """Obtain a fill for one order leg.

        Defaults to a :class:`SimulatedExecutor` built from the portfolio's
        *current* slippage, so restoring a book from disk can never execute
        against a stale cost model.

        ``order_key`` names the decision this leg belongs to so a real venue can
        refuse a second copy of it (see :class:`~.execution.Order`). It carries
        no accounting meaning: the modelled path ignores it entirely, which is
        what keeps the golden master exact.
        """
        executor = self._executor or SimulatedExecutor(slippage=self.slippage)
        return executor.execute(Order(side=order_side, reference_price=price,
                                      time=time,
                                      idempotency_key=order_key or time,
                                      quote_budget=quote_budget))

    # -- fee handling ---------------------------------------------------- #
    def _book_actual_fee(self, fill) -> tuple[float, float]:
        """Split a venue commission into (quote cost, base-asset units taken).

        Returns what must come off cash and off quantity respectively. Which
        one applies is decided per billed asset, and the fill carries the base
        asset so this does not have to be configured:

        * billed in the asset just traded  -> comes off the position
        * billed in the quote currency     -> comes off cash
        * billed in anything else (BNB)    -> comes off cash at the quote value
          the venue priced it at when it filled; recorded beside the book only
          when no such price came with the fill

        Guessing a rate would be worse than showing the fee separately, which is
        why an unpriced third-asset fee still lands in ``fees_external``. Until
        2026-09-16 every BNB fee did, so the former Binance venue channel's
        equity carried no commission at all (audit 2026-09-04, KROK 3).
        """
        if fill.fees:
            billed = dict(fill.fees)
        elif fill.fee_paid:
            billed = {fill.fee_asset or "": fill.fee_paid}
        else:
            return 0.0, 0.0
        base = (fill.base_asset or "").upper()
        priced = {k.upper(): v for k, v in (fill.fee_quote_values or {}).items()}

        fee_quote = 0.0
        fee_base = 0.0
        for raw_asset, amount in billed.items():
            if not amount:
                continue
            asset = (raw_asset or "").upper()
            if asset and base and asset == base:
                fee_base += amount
            elif asset in _QUOTE_LIKE:
                fee_quote += amount
            elif priced.get(asset) is not None:
                fee_quote += priced[asset]
                self.fees_converted[asset] = self.fees_converted.get(asset, 0.0) + amount
            else:
                self.fees_external[asset] = self.fees_external.get(asset, 0.0) + amount
        self.fees_quote += fee_quote
        return fee_quote, fee_base

    # -- opening and closing --------------------------------------------- #
    def _open(self, new_side: int, price: float, time: str,
              order_key: Optional[str] = None) -> None:
        if self.exposure < 1.0:
            self._open_partial(new_side, price, time, order_key)
            return
        # A venue sizes a long from the book's cash, so the position compounds
        # exactly as the backtest's does. The model needs no budget and gets none.
        budget = self.cash if (self._executor is not None and new_side > 0) else None
        fill = self._fill(opening_order_side(new_side), price, time, order_key,
                          quote_budget=budget)
        self.equity_before_entry = self.realized

        if fill.qty is None:
            # ---- modelled path: untouched, statement for statement --------
            self.realized = apply_fee(self.realized, self.fee_rate)   # entry fee
            self.side = new_side
            self.entry_fill = fill.price
            self.entry_equity = self.realized
            self.entry_time = time
            # Derived for reporting only; never read back into equity.
            self.qty = new_side * self.entry_equity / fill.price
            self.cash = self.entry_equity * (1.0 - new_side)
            return

        # ---- quantity-backed path: the venue's numbers, not the model's ----
        self.quantity_backed = True
        fee_quote, fee_base = self._book_actual_fee(fill)
        signed_qty = new_side * fill.qty
        notional = fill.qty * fill.price

        # Added to, not replaced: a sell floored to the lot size can leave dust
        # behind, and overwriting it would make that dust vanish from equity.
        self.qty = self.qty + signed_qty - (new_side * fee_base)
        self.cash = self.cash - (new_side * notional) - fee_quote
        self.side = new_side
        self.entry_fill = fill.price
        self.entry_time = time
        self.realized = self.cash + self.qty * fill.price
        self.entry_equity = self.realized

    def _open_partial(self, new_side: int, price: float, time: str,
                      order_key: Optional[str]) -> None:
        """Put ``exposure`` of equity into a long and keep the rest as cash.

        Modelled on the full-equity path: the fee comes off the invested part,
        exactly as the engine charges it on the whole equity when fully in.
        """
        if new_side != 1:
            raise ValueError("partial exposure is long-only")
        if self._executor is not None:
            raise NotImplementedError(
                "partial exposure on a venue needs the Kraken executor (not built yet)")
        fill = self._fill(opening_order_side(new_side), price, time, order_key)
        equity = self.realized
        invest = equity * self.exposure
        self.equity_before_entry = equity
        self.cash = equity - invest
        self.qty = apply_fee(invest, self.fee_rate) / fill.price
        self.side = new_side
        self.entry_fill = fill.price
        self.entry_time = time
        self.entry_equity = self.cash + self.qty * fill.price
        self.realized = self.entry_equity

    def _close_partial(self, price: float, time: str, reason: str,
                       order_key: Optional[str]) -> None:
        fill = self._fill(closing_order_side(self.side), price, time, order_key)
        self.cash = self.cash + apply_fee(self.qty * fill.price, self.fee_rate)
        self.qty = 0.0
        self.realized = self.cash
        self.trades.append(PaperTrade(
            entry_time=self.entry_time, exit_time=time, side=self.side,
            entry_price=self.entry_fill, exit_price=fill.price,
            net_return=self.realized / self.equity_before_entry - 1.0, exit_reason=reason,
        ).__dict__)
        self.side = 0

    def _rebalance(self, price: float, time: str) -> Optional[dict]:
        """Pull the position back to ``exposure`` of equity if it left the band.

        Charged the fee on the traded amount and no slippage, as measured in
        docs/KRAKEN_SIZING_RESULTS_2026-10-30.md (the XBT/GBP book costs ~0.2 bps).
        A no-op unless partial exposure with a band is configured.
        """
        if self.exposure >= 1.0 or self.rebalance_band is None or self.side == 0:
            return None
        amount = rebalance_amount(self.cash, self.qty * price, self.exposure,
                                  self.rebalance_band, self.min_rebalance)
        if amount is None:
            return None
        fee = abs(amount) * self.fee_rate
        self.qty = self.qty + amount / price
        self.cash = self.cash - amount - fee
        self.realized = self.cash + self.qty * price
        record = {"time": time, "price": price, "amount": amount, "fee": fee}
        self.rebalances.append(record)
        return record

    def _close(self, price: float, time: str, reason: str,
               order_key: Optional[str] = None) -> None:
        if self.exposure < 1.0:
            self._close_partial(price, time, reason, order_key)
            return
        fill = self._fill(closing_order_side(self.side), price, time, order_key)
        exit_fill = fill.price

        if fill.qty is None:
            # ---- modelled path: untouched, statement for statement --------
            gross = self.side * (exit_fill / self.entry_fill - 1.0)
            self.realized = apply_fee(self.entry_equity * (1.0 + gross), self.fee_rate)
            net = self.realized / self.equity_before_entry - 1.0
            self.trades.append(PaperTrade(
                entry_time=self.entry_time, exit_time=time, side=self.side,
                entry_price=self.entry_fill, exit_price=exit_fill,
                net_return=net, exit_reason=reason,
            ).__dict__)
            self.side = 0
            self.qty = 0.0
            self.cash = self.realized
            return

        # ---- quantity-backed path -----------------------------------------
        self.quantity_backed = True
        fee_quote, fee_base = self._book_actual_fee(fill)
        closed_side = self.side
        proceeds = fill.qty * exit_fill

        self.cash = self.cash + (closed_side * proceeds) - fee_quote
        self.qty = self.qty - (closed_side * fill.qty) - fee_base
        self.realized = self.cash + self.qty * exit_fill
        net = self.realized / self.equity_before_entry - 1.0
        self.trades.append(PaperTrade(
            entry_time=self.entry_time, exit_time=time, side=closed_side,
            entry_price=self.entry_fill, exit_price=exit_fill,
            net_return=net, exit_reason=reason,
        ).__dict__)
        self.side = 0

    def reconcile(self, target_side: int, price: float, time: str,
                  order_key: Optional[str] = None) -> Optional[dict]:
        """Move the portfolio to ``target_side``, trading at ``price`` if needed.

        Returns a dict describing the action taken (or None if already there).

        ``order_key`` defaults to ``time`` — the bar. Both legs of a flip share
        it: an executor distinguishes them by side, so one bar can produce at
        most one BUY and one SELL however many times the run is retried.
        """
        self.last_price = price
        target_side = int(target_side)
        if target_side == self.side:
            rebalanced = self._rebalance(price, time)
            if rebalanced is None:
                return None
            return {"time": time, "price": price, "from": self.side,
                    "to": self.side, "rebalance": rebalanced}
        action: dict[str, Any] = {"time": time, "price": price,
                                  "from": self.side, "to": target_side}
        if self.side != 0:
            self._close(price, time, reason="signal", order_key=order_key)
        if target_side != 0:
            self._open(target_side, price, time, order_key=order_key)
            rebalanced = self._rebalance(price, time)
            if rebalanced is not None:
                action["rebalance"] = rebalanced
        return action

    # -- reporting ------------------------------------------------------- #
    def equity(self, mark_price: Optional[float] = None) -> float:
        """Mark-to-market equity at ``mark_price`` (or last seen price)."""
        if self.side == 0:
            return self.realized
        price = mark_price if mark_price is not None else self.last_price
        if self.quantity_backed or self.exposure < 1.0:
            return self.cash + self.qty * price
        gross = self.side * (price / self.entry_fill - 1.0)
        return self.entry_equity * (1.0 + gross)

    def total_return(self, mark_price: Optional[float] = None) -> float:
        return self.equity(mark_price) / self.initial_capital - 1.0

    def position_value(self, mark_price: Optional[float] = None) -> float:
        """Mark-to-market value of the held quantity alone, without cash."""
        price = mark_price if mark_price is not None else self.last_price
        return self.qty * price

    # -- persistence ----------------------------------------------------- #
    def to_dict(self) -> dict:
        return asdict(self)

    @classmethod
    def from_dict(cls, d: dict) -> "PaperPortfolio":
        p = cls(
            fee_rate=d.get("fee_rate", 0.001),
            slippage=d.get("slippage", 0.0002),
            initial_capital=d.get("initial_capital", 10_000.0),
        )
        for k, v in d.items():
            setattr(p, k, v)

        # A book written before the quantity fields existed (every state the M5
        # Lambda has persisted) carries neither. Rebuild them from what it does
        # have, so loading an old state cannot leave the position looking flat.
        if "qty" not in d:
            p.qty = p.side * p.entry_equity / p.entry_fill if p.side and p.entry_fill else 0.0
        if "cash" not in d:
            p.cash = p.entry_equity * (1.0 - p.side) if p.side else p.realized
        if "fees_external" not in d or p.fees_external is None:
            p.fees_external = {}
        if "fees_converted" not in d or p.fees_converted is None:
            p.fees_converted = {}
        return p
