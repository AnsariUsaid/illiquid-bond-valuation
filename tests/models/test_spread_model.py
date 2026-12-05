"""The similar-bonds model and company correction."""

import numpy as np
import pandas as pd
import pytest

from illiquid.models.baselines import peer_average_spread
from illiquid.models.spread_model import COMPANY_SHRINK_K, fit_spread_model


def _late_truth_date(market):
    dates = sorted(market.truth["date"].unique())
    return pd.Timestamp(dates[-3])


def _model_vs_truth(market, spread_trades, value_date):
    model = fit_spread_model(spread_trades, value_date)
    truth = market.truth[market.truth["date"] == value_date].merge(market.bonds, on="bond_id")
    guess = model.base_spread(truth, value_date) + model.company_correction(truth["issuer_id"])
    return model, truth, guess


def test_model_beats_the_peer_average_baseline(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    _, truth, guess = _model_vs_truth(market, spread_trades, value_date)
    peer = peer_average_spread(spread_trades, market.bonds, value_date)
    model_error = np.mean(np.abs(guess - truth["true_spread_bps"]))
    peer_error = np.mean(np.abs(truth["bond_id"].map(peer) - truth["true_spread_bps"]))
    assert model_error < peer_error


def test_training_is_repeatable(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    _, _, first = _model_vs_truth(market, spread_trades, value_date)
    _, _, second = _model_vs_truth(market, spread_trades, value_date)
    np.testing.assert_array_equal(first, second)


def test_future_trades_change_nothing(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    _, _, clean = _model_vs_truth(market, spread_trades, value_date)
    future_junk = spread_trades[spread_trades["trade_date"] >= value_date].assign(spread_bps=99_999.0)
    poisoned = pd.concat([spread_trades[spread_trades["trade_date"] < value_date], future_junk])
    _, _, with_junk = _model_vs_truth(market, poisoned, value_date)
    np.testing.assert_array_equal(clean, with_junk)


def test_unknown_sector_still_gets_a_sensible_guess(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    model = fit_spread_model(spread_trades, value_date)
    rows = market.bonds.head(5).assign(sector="Space Mining")
    guess = model.base_spread(rows, value_date)
    assert np.isfinite(guess).all() and (guess > 0).all()


def test_company_correction_is_shrunk_for_few_trades(small_market):
    market, _, spread_trades, _ = small_market
    value_date = _late_truth_date(market)
    model = fit_spread_model(spread_trades, value_date)
    recent = spread_trades[(spread_trades["trade_date"] < value_date)
                           & (spread_trades["trade_date"] >= value_date - pd.Timedelta(days=90))]
    counts = recent["issuer_id"].value_counts()
    one_trade = counts[counts == 1].index
    for issuer in one_trade:
        row = recent[recent["issuer_id"] == issuer]
        raw_gap = row["spread_bps"].iloc[0] - model.base_spread(row, row["trade_date"]).item()
        assert model.company_correction_bps[issuer] == pytest.approx(raw_gap / (1 + COMPANY_SHRINK_K))


def test_company_never_seen_gets_zero_correction(small_market):
    market, _, spread_trades, _ = small_market
    model = fit_spread_model(spread_trades, _late_truth_date(market))
    assert model.company_correction(pd.Series(["NOBODY"]))[0] == 0.0


def test_too_few_trades_raises(small_market):
    _, _, spread_trades, _ = small_market
    with pytest.raises(ValueError):
        fit_spread_model(spread_trades, spread_trades["trade_date"].min() + pd.Timedelta(days=1))
