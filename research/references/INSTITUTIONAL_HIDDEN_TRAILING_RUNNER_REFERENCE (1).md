# Institutional Hidden Trailing + Runner Architecture — Reference Research

## REFERENCE ONLY — NOT A PRODUCTION SPECIFICATION

This document contains an external/AI proposal for a hidden, adaptive, data-driven trailing/runner exit architecture.

Use this as a RESEARCH/REFERENCE source only.

Do NOT blindly copy any numeric threshold, multiplier, percentile, bucket size, sample size, fallback rule, or code/file structure.

### Useful architectural concepts to evaluate

- no permanent fixed full-exit R target
- hidden/local stop and trailing logic
- favorable-direction-only ratchet
- HWM/LWM state
- trail outside normal pullback/noise envelope
- volatility / structure / liquidity / microstructure-aware exit research
- pullback-distribution calibration from PAPER/SHADOW data
- counterfactual measurement of premature exits vs give-back
- runner logic for large-move capture
- structure/regime deterioration as possible exit evidence
- SHADOW-first implementation before any production promotion

### Explicitly unverified examples in the source below

Treat as examples only, not approved contracts:

- minimum 50 trades
- 75th–85th pullback percentiles
- realized-vol baseline 0.20
- trend thresholds 0.6 / 0.3 / 0.2
- multipliers 1.3 / 0.7 / 1.2 / 0.8
- GEX distance threshold 1%
- microstructure stress thresholds 0.7 / 0.8
- 70/30 learned/current blending
- 0.2% minimum trail
- 5% maximum trail
- ATR multipliers 1.0 / 1.25 / 1.5
- 3% 'large move' threshold
- any bucket definition or regime labels
- any assumption that these inputs already have compatible units in V3.3

### Required usage instruction for future AI/Cursor prompts

Also inspect:

`research/references/INSTITUTIONAL_HIDDEN_TRAILING_RUNNER_REFERENCE.md`

Use it as REFERENCE ONLY, not as an implementation specification.

Extract useful architectural ideas, then independently derive the final hidden stop / trailing / runner design from:
- ACTUAL V3.3 code and runtime contracts
- verified research/library
- persisted PAPER/SHADOW data
- verified exchange semantics
- causal feature availability
- validation evidence

If the reference conflicts with stronger current V3.3 evidence, preserve the stronger V3.3 behavior.

Do not invent thresholds just to make the system executable.
Keep unresolved numeric contracts SHADOW / UNRESOLVED.

---

# ORIGINAL EXTERNAL REFERENCE

## KEY INSTITUTIONAL PRINCIPLES

| **PrincipleExplanation**     |                                                        |
| ---------------------------- | ------------------------------------------------------ |
| **No Fixed R-Multiple**      | 1.5R fixed target nahi, trend ko chalne do             |
| **Data-Driven Trail**        | Volatility, pullback distribution, ATR, trend strength |
| **Favorable Direction Only** | Stop sirf up (long) / down (short) move kare           |
| **Outside Normal Noise**     | Trail normal retracement se bahar ho                   |
| **Adaptive Width**           | Strong trend = wider, weak trend = tighter             |
| **Structure/Regime Aware**   | GEX flip, trend exhaustion, volatility regime          |
| **Hidden**                   | Exchange par resting stop nahi, local engine me        |
| **Fail-Closed**              | Stale/missing data → hold, not blind exit              |

---

## ALGO EXECUTION - SYSTEM DESIGN

### PHASE 1: DATA COLLECTION & CALIBRATION (SHADOW FIRST)

python

```
class PullbackStatistics:
    """
    Learns from actual PAPER/SHADOW data:
    - Typical adverse retracement after favorable moves
    - Regime-specific pullback distributions
    - Optimal trail distance (premature exit vs profit give-back)
    """
    
    def __init__(self):
        # Store historical pullbacks by regime, move size, volatility
        self.pullback_history = {
            "MEAN_REVERSION": [],
            "TRENDING": [],
            "MIXED": [],
        }
        self.volatility_buckets = {}  # Low/Medium/High vol buckets
        self.move_size_buckets = {}   # Small/Medium/Large move buckets
    
    def record_pullback(
        self,
        regime: str,
        move_size_pct: float,
        pullback_pct: float,
        volatility: float,
        was_exited: bool,  # Did trail get hit?
        profit_captured: float,
    ):
        """Store each pullback event for calibration."""
        bucket = self._get_bucket(regime, move_size_pct, volatility)
        self.pullback_history[bucket].append({
            "pullback": pullback_pct,
            "was_exited": was_exited,
            "profit": profit_captured,
        })
    
    def get_optimal_trail_distance(
        self,
        regime: str,
        move_size_pct: float,
        volatility: float,
    ) -> float:
        """
        Calculate optimal trail distance based on historical data.
        Balances: premature stop-out vs profit give-back vs trend capture.
        """
        bucket = self._get_bucket(regime, move_size_pct, volatility)
        history = self.pullback_history.get(bucket, [])
        
        if len(history) < 50:  # Insufficient data
            return self._fallback_distance(volatility, regime)
        
        # Find distance that maximizes: (trend_capture - premature_exits)
        # This is the core calibration logic
        return self._compute_optimal_distance(history)
    
    def _compute_optimal_distance(self, history: list) -> float:
        """
        Find trail distance that gives best trade-off:
        - Minimizes premature stop-outs
        - Maximizes profit capture
        - Avoids excessive give-back
        """
        # Sort by pullback size
        pullbacks = sorted([h["pullback"] for h in history])
        
        # Find 75th-85th percentile (captures most trends, avoids noise)
        # This is learned from data, not fixed
        percentile = self._find_optimal_percentile(history)
        return np.percentile(pullbacks, percentile)
```

svgsvg

---

### PHASE 2: REAL-TIME TRAILING ENGINE

python

```
class InstitutionalTrailingStop:
    """
    Real-time adaptive trailing stop engine.
    Uses multiple data sources to determine optimal trail distance.
    """
    
    def __init__(self, config, pullback_stats):
        self.config = config
        self.stats = pullback_stats
        self.hwm = None       # High-water mark (long)
        self.lwm = None       # Low-water mark (short)
        self.trail_distance = None
        self.last_update_time = None
    
    def update(
        self,
        position: Position,
        current_price: float,
        atr: float,
        realized_vol: float,
        regime: str,
        trend_strength: float,
        gex_flip: float,
        liquidity_score: float,
        microstructure_stress: float,
    ) -> Optional[float]:
        """
        Update trailing stop based on all available data.
        Returns: New trail price (or None if unchanged)
        """
        
        # 1. Update HWM/LWM
        if position.side == "long":
            if self.hwm is None or current_price > self.hwm:
                self.hwm = current_price
            mark = self.hwm
        else:
            if self.lwm is None or current_price < self.lwm:
                self.lwm = current_price
            mark = self.lwm
        
        # 2. Calculate trail distance using multiple factors
        trail_distance = self._calculate_trail_distance(
            position=position,
            current_price=current_price,
            atr=atr,
            realized_vol=realized_vol,
            regime=regime,
            trend_strength=trend_strength,
            gex_flip=gex_flip,
            liquidity_score=liquidity_score,
            microstructure_stress=microstructure_stress,
        )
        
        # 3. Apply ratchet (favorable direction only)
        new_trail = mark - trail_distance if position.side == "long" else mark + trail_distance
        
        # Long: trail should only move UP
        if position.side == "long":
            if self.trail_distance is None or new_trail > self.trail_distance:
                self.trail_distance = new_trail
            return self.trail_distance
        
        # Short: trail should only move DOWN
        else:
            if self.trail_distance is None or new_trail < self.trail_distance:
                self.trail_distance = new_trail
            return self.trail_distance
    
    def _calculate_trail_distance(
        self,
        position: Position,
        current_price: float,
        atr: float,
        realized_vol: float,
        regime: str,
        trend_strength: float,
        gex_flip: float,
        liquidity_score: float,
        microstructure_stress: float,
    ) -> float:
        """
        Multi-factor trail distance calculation.
        Each factor contributes, but none dominates arbitrarily.
        """
        
        # 1. ATR-based base (the anchor)
        atr_multiplier = self._get_atr_multiplier(regime, trend_strength)
        base_distance = atr * atr_multiplier
        
        # 2. Volatility adjustment
        vol_multiplier = 1.0 + (realized_vol - 0.20) * 0.5
        # Higher volatility → wider trail
        # Lower volatility → tighter trail
        
        # 3. Trend strength adjustment
        if trend_strength > 0.6:  # Strong trend
            trend_multiplier = 1.3   # Wider trail, let it run
        elif trend_strength < 0.3:  # Weak trend
            trend_multiplier = 0.7   # Tighter trail, protect profits
        else:
            trend_multiplier = 1.0
        
        # 4. Structure adjustment (GEX flip)
        if gex_flip and abs(current_price - gex_flip) / current_price < 0.01:
            # Near GEX flip → structure may reverse
            structure_multiplier = 0.8  # Tighter trail
        else:
            structure_multiplier = 1.0
        
        # 5. Liquidity adjustment
        if liquidity_score < 0.5:  # Low liquidity
            liq_multiplier = 1.2   # Wider trail (slippage risk)
        else:
            liq_multiplier = 1.0
        
        # 6. Microstructure stress
        if microstructure_stress > 0.7:  # High stress
            stress_multiplier = 0.8   # Tighter trail (exit early)
        else:
            stress_multiplier = 1.0
        
        # Combine
        distance = (
            base_distance
            * vol_multiplier
            * trend_multiplier
            * structure_multiplier
            * liq_multiplier
            * stress_multiplier
        )
        
        # 7. Apply learned calibration from historical data
        if self.stats.has_sufficient_data():
            calibrated = self.stats.get_optimal_trail_distance(
                regime=regime,
                move_size_pct=abs(current_price - position.entry_price) / position.entry_price,
                volatility=realized_vol,
            )
            # Blend: 70% learned, 30% current (smooth transition)
            distance = 0.7 * calibrated + 0.3 * distance
        
        # 8. Bounds (safety caps)
        min_distance = current_price * 0.002  # 0.2% minimum
        max_distance = current_price * 0.05   # 5% maximum
        distance = max(min_distance, min(distance, max_distance))
        
        return distance
    
    def _get_atr_multiplier(self, regime: str, trend_strength: float) -> float:
        """ATR multiplier based on regime and trend strength."""
        if regime == "TRENDING" and trend_strength > 0.6:
            return 1.5   # Wide, let trend run
        elif regime == "TRENDING":
            return 1.25
        elif regime == "MEAN_REVERSION":
            return 1.0   # Tighter, mean reversion expected
        else:
            return 1.25
```

svgsvg

---

### PHASE 3: STRUCTURE-BASED EXIT (Not Just Price)

python

```
class StructureBasedExit:
    """
    Exit when structure/trend/volatility evidence deteriorates.
    Not just price hitting a fixed target.
    """
    
    def should_exit(
        self,
        position: Position,
        current_price: float,
        regime: str,
        gex_flip: float,
        volatility_trend: str,  # rising / falling / stable
        trend_strength: float,
        microstructure_stress: float,
        hwm: float,
        lwm: float,
    ) -> Tuple[bool, str]:
        """
        Determine if exit is justified based on structural evidence.
        Returns: (should_exit, reason)
        """
        
        # 1. Structure breakdown
        if gex_flip and self._structure_broken(current_price, gex_flip, position.side):
            return True, "STRUCTURE_BREAKDOWN"
        
        # 2. Regime deterioration
        if self._regime_deteriorated(position.entry_regime, regime):
            return True, "REGIME_DETERIORATION"
        
        # 3. Volatility surge (protective exit)
        if volatility_trend == "rising" and microstructure_stress > 0.8:
            return True, "VOLATILITY_SURGE"
        
        # 4. Trend exhaustion
        if trend_strength < 0.2 and self._large_move_made(position, current_price):
            return True, "TREND_EXHAUSTION"
        
        # 5. Trail hit (normal)
        if self._trail_hit(position, current_price):
            return True, "TRAIL_HIT"
        
        return False, ""
    
    def _structure_broken(self, price: float, gex_flip: float, side: str) -> bool:
        """Check if GEX structure is broken."""
        if side == "long":
            return price < gex_flip * 0.99  # 1% below flip
        else:
            return price > gex_flip * 1.01  # 1% above flip
    
    def _regime_deteriorated(self, entry_regime: str, current_regime: str) -> bool:
        """Check if regime has meaningfully deteriorated."""
        if entry_regime == "TRENDING" and current_regime == "MEAN_REVERSION":
            return True
        return False
    
    def _large_move_made(self, position: Position, current_price: float) -> bool:
        """Check if large move already made (trend exhaustion)."""
        move_pct = abs(current_price - position.entry_price) / position.entry_price
        return move_pct > 0.03  # 3% move already captured
```

svgsvg

---

### PHASE 4: CALIBRATION LOOP (Continuous Learning)

python

```
class TrailCalibrator:
    """
    Continuously learns optimal trail distances from PAPER trades.
    Updates calibration as more data becomes available.
    """
    
    def __init__(self):
        self.trade_history = []
        self.calibration_window = 50  # Minimum trades for calibration
    
    def record_trade(self, trade: dict):
        """Record each completed trade for calibration."""
        self.trade_history.append({
            "entry": trade["entry"],
            "exit": trade["exit"],
            "side": trade["side"],
            "hwm": trade["hwm"],
            "lwm": trade["lwm"],
            "trail_distance": trade["trail_distance"],
            "regime": trade["regime"],
            "volatility": trade["volatility"],
            "pullback_max": trade["pullback_max"],
            "profit_captured": trade["profit_captured"],
            "premature_exit": trade["premature_exit"],  # True if trail got hit too early
        })
        
        if len(self.trade_history) >= self.calibration_window:
            self._recalibrate()
    
    def _recalibrate(self):
        """
        Recalculate optimal trail parameters based on trade history.
        This is where the system learns from its own performance.
        """
        # Group by regime and volatility bucket
        # For each group, find trail distance that:
        # 1. Minimizes premature exits
        # 2. Maximizes profit captured
        # 3. Avoids excessive give-back
        
        # Update global calibration parameters
        pass
```

svgsvg

---

## IMPLEMENTATION PHASES

| **PhaseActionStatus** |                                       |                    |
| --------------------- | ------------------------------------- | ------------------ |
| **1**                 | PullbackStatistics (learn from data)  | 📋 SHADOW          |
| **2**                 | InstitutionalTrailingStop (real-time) | 📋 SHADOW          |
| **3**                 | StructureBasedExit (regime-aware)     | 📋 SHADOW          |
| **4**                 | TrailCalibrator (continuous learning) | 📋 SHADOW          |
| **5**                 | Production Activation                 | ⏳ After validation |

---

## SHADOW OUTPUT FORMAT

csv

```
timestamp,symbol,side,entry,hwm,current,trail_distance,trail_price,regime,atr,vol,trend_strength,gex_flip,liquidity,micro_stress,should_exit,reason,decision_influence
2026-09-04 15:00:00,BTC,long,100000,100800,100800,0.0075,100050,TRENDING,150,0.25,0.65,100200,0.8,0.2,False,,NONE
2026-09-04 15:30:00,BTC,long,100000,101500,101500,0.0075,100700,TRENDING,150,0.25,0.70,100200,0.8,0.2,False,,NONE
2026-09-04 16:00:00,BTC,long,100000,102400,102400,0.0075,101500,TRENDING,150,0.25,0.75,100200,0.8,0.2,False,,NONE
2026-09-04 16:30:00,BTC,long,100000,103000,103000,0.0075,102300,TRENDING,150,0.25,0.70,100200,0.8,0.2,False,,NONE
2026-09-04 17:00:00,BTC,long,100000,102400,103000,0.0075,102300,TRENDING,150,0.25,0.30,100200,0.8,0.2,True,REGIME_DETERIORATION,NONE
```

svgsvg

---

## SUMMARY - INSTITUTIONAL VS RETAIL

| **AspectRetail (Current)Institutional (Proposed)** |              |                                          |
| -------------------------------------------------- | ------------ | ---------------------------------------- |
| Trail                                              | ❌ ABSENT     | ✅ HWM/LWM based                          |
| Stop Update                                        | ❌ NEVER      | ✅ Continuous ratchet                     |
| Target                                             | ❌ Fixed 1.5R | ✅ Dynamic trend capture                  |
| Inputs                                             | ❌ Price only | ✅ ATR, vol, regime, structure, liquidity |
| Calibration                                        | ❌ None       | ✅ Learns from PAPER data                 |
| Exit Reason                                        | ❌ Price only | ✅ Structure/regime evidence              |

---

**Sir, ye institutional trailing stop architecture hai. Kya main ise SHADOW me implement karun?**

- **"EXECUTE"** → Phase 1-4 shadow implementation start karunga
- **"WAIT"** → Ruken, kuch aur discuss karein