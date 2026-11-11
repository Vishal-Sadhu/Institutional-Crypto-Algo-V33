"""
DIAGNOSTIC ONLY — not part of the engine, deleted after use.
Runs the REAL, unmodified BacktestEngine end-to-end (required for correct
adapter/rolling-window state) and monkey-patches (at runtime, not in the
source file) a read-only wrapper around scorer.compute() to capture the
FULL InstitutionalScore component breakdown for the Aug 18-22 2026 window.
No engine or scoring logic is altered — only observed.
"""
import datetime
import sys
from pathlib import Path

sys.path.insert(0, r"C:\Users\Human\Desktop\Crypto_Algo\V3.2")
from backtesting.historical_loader import HistoricalLoader
from backtesting import backtest_engine as be
from scoring.institutional_scorer import InstitutionalScorer

DATA_DIR = Path(r"C:\Users\Human\Desktop\Crypto_Algo\V3.2\backtesting\data")

WATCH_START = datetime.datetime(2026, 8, 18, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000
WATCH_END = datetime.datetime(2026, 8, 22, 0, 0, tzinfo=datetime.timezone.utc).timestamp() * 1000


def to_dt(ms):
    return datetime.datetime.fromtimestamp(float(ms) / 1000, datetime.timezone.utc)


def main():
    loader = HistoricalLoader(data_dir=DATA_DIR)
    ds = loader.load_dataset("BTC", days=180)

    scorer = InstitutionalScorer()
    engine = be.BacktestEngine(scorer=scorer, asset="BTC", capital=100_000.0, min_score=65.0)

    last_ts_box = {"ts": None}
    orig_cvd = be._compute_cvd_score

    def traced_cvd(history, window=30):
        if history:
            last_ts_box["ts"] = history[-1].ts_ms + 60_000.0
        return orig_cvd(history, window=window)

    be._compute_cvd_score = traced_cvd

    rows = []
    orig_compute = scorer.compute

    def traced_compute(inputs, asset):
        result = orig_compute(inputs, asset=asset)
        ts = last_ts_box["ts"]
        if ts is not None and WATCH_START <= ts <= WATCH_END:
            rows.append({
                "ts": ts,
                "bias": inputs.bias,
                "dealer_pos": result.component_dealer_positioning,
                "cvd": result.component_spot_perp_cvd,
                "opt_flow": result.component_options_flow,
                "oi_fund": result.component_oi_funding,
                "liq": result.component_liquidity_liq,
                "mkt_struct": result.component_market_structure,
                "order_flow": result.component_order_flow,
                "vanna_charm": result.component_vanna_charm,
                "xex": result.component_cross_exchange,
                "footprint": result.component_footprint,
                "raw": result.raw_score,
                "corr_adj": result.correlation_adjusted_score,
                "conf_bonus": result.confirmation_bonus,
                "conflict_pen": result.conflict_penalty,
                "final": result.final_score,
            })
        return result

    scorer.compute = traced_compute

    print("Running full 180d BTC backtest, capturing full score breakdown Aug 18-22...")
    trades = engine.run(ds)
    print(f"\nDone. Total trades: {len(trades)}")

    bull = [r for r in rows if r["bias"] == "BULLISH"]
    print(f"\nBULLISH bars captured: {len(bull)}")

    print()
    print("=" * 150)
    print("Hourly snapshot (first BULLISH bar each hour) — full component breakdown")
    print("=" * 150)
    hdr = (f"{'time':16s} {'dealer':>7s} {'cvd':>6s} {'optflow':>7s} {'oifund':>7s} "
           f"{'liq':>6s} {'mkt':>6s} {'oflow':>6s} {'vc':>5s} {'xex':>6s} {'foot':>5s} "
           f"{'raw':>6s} {'corradj':>7s} {'+bonus':>6s} {'-pen':>5s} {'FINAL':>6s}")
    print(hdr)
    seen_hours = set()
    for r in bull:
        hk = to_dt(r["ts"]).strftime("%Y-%m-%d %H:00")
        if hk in seen_hours:
            continue
        seen_hours.add(hk)
        print(f"{to_dt(r['ts']).strftime('%m-%d %H:%M'):16s} "
              f"{r['dealer_pos']:7.2f} {r['cvd']:6.1f} {r['opt_flow']:7.2f} {r['oi_fund']:7.2f} "
              f"{r['liq']:6.2f} {r['mkt_struct']:6.1f} {r['order_flow']:6.1f} {r['vanna_charm']:5.1f} "
              f"{r['xex']:6.2f} {r['footprint']:5.1f} "
              f"{r['raw']:6.2f} {r['corr_adj']:7.2f} {r['conf_bonus']:6.1f} {r['conflict_pen']:5.1f} "
              f"{r['final']:6.2f}")

    # Peak bullish bar overall in the window (closest any bar got to firing after slots freed)
    after_free = [r for r in bull if r["ts"] >= datetime.datetime(2026, 8, 19, 15, 26, tzinfo=datetime.timezone.utc).timestamp() * 1000]
    if after_free:
        peak = max(after_free, key=lambda r: r["final"])
        print()
        print(f"Peak BULLISH final_score AFTER slots freed (Aug 19 15:26) and BEFORE next entry: "
              f"{peak['final']:.2f} at {to_dt(peak['ts'])}")
        print(f"  Full component row: {peak}")


if __name__ == "__main__":
    main()
