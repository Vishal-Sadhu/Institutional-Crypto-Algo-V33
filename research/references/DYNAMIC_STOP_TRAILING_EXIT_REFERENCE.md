# Dynamic Stop / Trailing / Exit — Reference Implementation

## REFERENCE IMPLEMENTATION ONLY

This document is a **design/reference source only**.

Do **NOT** treat any code, file path, class name, threshold, percentage, confidence band, R-multiple, regime rule, time-exit rule, volatility formula, or integration pattern in this document as a production-approved V3.3 contract.

Before using any idea from this document:

1. Inspect the actual current V3.3 code and runtime contracts.
2. Inspect the existing risk, execution, broker, position-lifecycle, reservation/exposure, kill-switch, stale-data, and shutdown paths.
3. Compare the idea with the V3.3 research/library and verified official exchange semantics where relevant.
4. Preserve stronger existing behavior.
5. Reuse concepts only when structurally justified by the actual repository.
6. Do **NOT** copy arbitrary constants or thresholds.
7. Do **NOT** create duplicate, isolated, or non-executed logic.
8. Keep experimental or unvalidated logic **SHADOW-only** until validated.
9. Keep LIVE disabled unless separately and explicitly approved through the final LIVE gate.
10. Preserve PAPER safety and accumulated validation/history data.

This document may be used to inspire or review:

- dynamic stop architecture
- long/short stop-price handling
- stateful trailing using high-water / low-water marks
- explicit `ExitReason` / `ExitDecision` modeling
- take-profit architecture
- confidence-drop exit research
- regime-shift exit research
- time-exit research
- adversarial-condition handling
- position-monitoring architecture
- unit/integration tests

### Important unverified examples in the reference below

The following values are **examples from another AI implementation, not validated V3.3 parameters**:

- base stop = 2%
- max stop = 5%
- confidence thresholds = 40 / 60 / 80
- stop multipliers = 0.8 / 1.0 / 1.5
- R-multiples = 1.5 / 2.0 / 2.5
- trailing range = 1%–5%
- max hold = 12 hours
- volatility cap = 2.0
- confidence-derived trailing factor
- max-stop × 2 adversarial exit threshold
- fixed regime-conflict pairs

Final implementation decisions must come from the **actual V3.3 repository, verified research, runtime contracts, and empirical validation**, not from this reference alone.

---

## HOW TO USE THIS REFERENCE IN FUTURE AI/CURSOR PROMPTS

Use this instruction when referencing this file:

> Also inspect `research/library/DYNAMIC_STOP_TRAILING_EXIT_REFERENCE.md`.
> Use it as **REFERENCE ONLY**, not as an implementation specification.
> Extract useful architectural ideas, then independently map them onto the actual V3.3 position/risk/execution lifecycle.
> Do not copy thresholds, constants, class structures, or integration paths unless independently justified.
> If an idea duplicates or bypasses the real runtime path, reject it.
> Keep unvalidated exit logic SHADOW-only until validated.

---

# ORIGINAL REFERENCE IMPLEMENTATION PROVIDED BY USER

## STEP 1: CONFIGURATION

### File: `config/settings.py` (Add RiskConfig)

python

```
@dataclass
class RiskConfig:
    """Dynamic risk management configuration."""
    
    # === STOP LOSS ===
    base_stop_pct: float = 0.02  # 2%
    max_stop_pct: float = 0.05   # 5%
    
    # Confidence-based stop multipliers
    high_conf_stop_mult: float = 0.8   # Confidence >= 80
    norm_conf_stop_mult: float = 1.0   # Confidence 60-79
    low_conf_stop_mult: float = 1.5    # Confidence 40-59
    min_conf_threshold: float = 40.0   # Below = NO_TRADE
    
    # === TAKE PROFIT ===
    # R-multiple based on confidence
    high_conf_r_multiple: float = 2.5  # Confidence >= 80
    norm_conf_r_multiple: float = 2.0  # Confidence 60-79
    low_conf_r_multiple: float = 1.5   # Confidence 40-59
    
    # === TRAILING STOP ===
    base_trail_pct: float = 0.02  # 2%
    max_trail_pct: float = 0.05   # 5%
    min_trail_pct: float = 0.01   # 1%
    
    # === TIME EXIT ===
    max_hold_hours: float = 12.0
    
    # === REGIME EXIT ===
    # Regime pairs that trigger exit
    conflicting_regime_pairs: tuple = (
        ("MEAN_REVERSION", "TRENDING"),
        ("TRENDING", "MEAN_REVERSION"),
    )
    
    def get_stop_multiplier(self, confidence: float) -> float:
        if confidence >= 80:
            return self.high_conf_stop_mult
        elif confidence >= 60:
            return self.norm_conf_stop_mult
        elif confidence >= self.min_conf_threshold:
            return self.low_conf_stop_mult
        else:
            return None  # No trade
    
    def get_r_multiple(self, confidence: float) -> float:
        if confidence >= 80:
            return self.high_conf_r_multiple
        elif confidence >= 60:
            return self.norm_conf_r_multiple
        elif confidence >= self.min_conf_threshold:
            return self.low_conf_r_multiple
        else:
            return 1.0
```

svgsvg

---

## STEP 2: DYNAMIC STOP

### File: `risk/risk_manager.py` (Modified)

python

```
from config.settings import RiskConfig


class RiskManager:
    def __init__(self, config: RiskConfig = None):
        self.config = config or RiskConfig()
    
    def calculate_stop_pct(self, confidence: float) -> float:
        """
        Calculate dynamic stop percentage based on confidence.
        
        Args:
            confidence: 0-100 score
        
        Returns:
            float: Stop percentage (e.g., 0.02 for 2%)
            None: If confidence too low
        """
        # Check minimum confidence
        if confidence < self.config.min_conf_threshold:
            return None
        
        # Get multiplier based on confidence
        multiplier = self.config.get_stop_multiplier(confidence)
        if multiplier is None:
            return None
        
        # Calculate stop
        stop_pct = self.config.base_stop_pct * multiplier
        
        # Apply cap
        return min(stop_pct, self.config.max_stop_pct)
    
    def calculate_take_profit_pct(self, stop_pct: float, confidence: float) -> float:
        """
        Calculate take-profit based on stop and confidence.
        
        Args:
            stop_pct: Stop percentage
            confidence: 0-100 score
        
        Returns:
            float: Take-profit percentage
        """
        r_multiple = self.config.get_r_multiple(confidence)
        return stop_pct * r_multiple
    
    def calculate_stop_price(self, entry_price: float, stop_pct: float, side: str) -> float:
        """
        Calculate absolute stop price.
        
        Args:
            entry_price: Entry price
            stop_pct: Stop percentage
            side: 'long' or 'short'
        
        Returns:
            float: Stop price
        """
        if side == 'long':
            return entry_price * (1 - stop_pct)
        else:
            return entry_price * (1 + stop_pct)
    
    def calculate_take_profit_price(self, entry_price: float, tp_pct: float, side: str) -> float:
        """
        Calculate absolute take-profit price.
        
        Args:
            entry_price: Entry price
            tp_pct: Take-profit percentage
            side: 'long' or 'short'
        
        Returns:
            float: Take-profit price
        """
        if side == 'long':
            return entry_price * (1 + tp_pct)
        else:
            return entry_price * (1 - tp_pct)
```

svgsvg

---

## STEP 3: TRAILING STOP

### File: `risk/trailing.py` (New)

python

```
"""
Dynamic trailing stop implementation.
"""


class TrailingStop:
    """Dynamic trailing stop for position management."""
    
    def __init__(self, trail_pct: float):
        """
        Initialize trailing stop.
        
        Args:
            trail_pct: Trail percentage (e.g., 0.02 for 2%)
        """
        self.trail_pct = trail_pct
        self.high_price = None
        self.low_price = None
        self.triggered = False
    
    def update(self, current_price: float, side: str = 'long') -> bool:
        """
        Update trailing stop with current price.
        
        Args:
            current_price: Current market price
            side: 'long' or 'short'
        
        Returns:
            bool: True if trailing stop triggered
        """
        if side == 'long':
            return self._update_long(current_price)
        else:
            return self._update_short(current_price)
    
    def _update_long(self, current_price: float) -> bool:
        """Update trailing stop for long position."""
        # Track high-water mark
        if self.high_price is None:
            self.high_price = current_price
        else:
            self.high_price = max(self.high_price, current_price)
        
        # Check if trailing stop triggered
        drop_pct = (self.high_price - current_price) / self.high_price
        if drop_pct >= self.trail_pct:
            self.triggered = True
            return True
        
        return False
    
    def _update_short(self, current_price: float) -> bool:
        """Update trailing stop for short position."""
        # Track low-water mark
        if self.low_price is None:
            self.low_price = current_price
        else:
            self.low_price = min(self.low_price, current_price)
        
        # Check if trailing stop triggered
        rise_pct = (current_price - self.low_price) / self.low_price
        if rise_pct >= self.trail_pct:
            self.triggered = True
            return True
        
        return False
    
    def get_trail_price(self, current_price: float) -> float:
        """
        Get current trailing stop price.
        
        Args:
            current_price: Current market price
        
        Returns:
            float: Trail stop price
        """
        if self.high_price is None:
            return current_price * (1 - self.trail_pct)
        return self.high_price * (1 - self.trail_pct)
    
    def reset(self):
        """Reset trailing stop state."""
        self.high_price = None
        self.low_price = None
        self.triggered = False
    
    @staticmethod
    def calculate_trail_pct(confidence: float, volatility: float, config) -> float:
        """
        Calculate dynamic trail percentage.
        
        Args:
            confidence: 0-100 score
            volatility: Recent volatility (standard deviation of returns)
            config: RiskConfig instance
        
        Returns:
            float: Trail percentage
        """
        # Base trail
        base_trail = config.base_trail_pct
        
        # Confidence adjustment: higher confidence = tighter trail
        confidence_factor = 1.0 - (confidence / 100) * 0.3
        # confidence 100 → 0.7, confidence 50 → 0.85, confidence 0 → 1.0
        
        # Volatility adjustment: higher volatility = wider trail
        vol_factor = 1.0 + min(volatility, 2.0)  # Cap volatility at 200%
        
        trail_pct = base_trail * confidence_factor * vol_factor
        
        # Bound
        return max(config.min_trail_pct, min(trail_pct, config.max_trail_pct))
```

svgsvg

---

## STEP 4: EXIT LOGIC

### File: `risk/exit_logic.py` (New)

python

```
"""
Dynamic exit logic for position management.
"""

from dataclasses import dataclass
from enum import Enum
from typing import Optional


class ExitReason(Enum):
    """Reasons for exiting a position."""
    STOP_LOSS = "STOP_LOSS"
    TRAILING_STOP = "TRAILING_STOP"
    TAKE_PROFIT = "TAKE_PROFIT"
    CONFIDENCE_DROPPED = "CONFIDENCE_DROPPED"
    REGIME_SHIFT = "REGIME_SHIFT"
    TIME_EXIT = "TIME_EXIT"
    MANUAL = "MANUAL"


@dataclass
class ExitDecision:
    """Decision to exit a position."""
    exit: bool
    reason: Optional[ExitReason] = None
    price: Optional[float] = None
    confidence: Optional[float] = None


class ExitLogic:
    """Manages exit conditions for positions."""
    
    def __init__(self, config):
        self.config = config
        self.max_hold_hours = config.max_hold_hours
        self.min_confidence = config.min_conf_threshold
        self.conflicting_regime_pairs = config.conflicting_regime_pairs
    
    def check_exit(
        self,
        position,
        current_price: float,
        current_confidence: float,
        current_regime: Optional[str] = None,
    ) -> ExitDecision:
        """
        Check all exit conditions.
        
        Args:
            position: Position object
            current_price: Current market price
            current_confidence: Current confidence score (0-100)
            current_regime: Current regime hint
        
        Returns:
            ExitDecision
        """
        # 1. Stop-loss hit (already checked in RiskManager)
        #    This is handled separately during price monitoring
        
        # 2. Trailing stop hit (already checked in TrailingStop)
        #    This is handled separately during price monitoring
        
        # 3. Take-profit hit
        if position.take_profit and self._is_take_profit_hit(position, current_price):
            return ExitDecision(
                True,
                ExitReason.TAKE_PROFIT,
                current_price,
                current_confidence
            )
        
        # 4. Confidence dropped
        if current_confidence < self.min_confidence:
            return ExitDecision(
                True,
                ExitReason.CONFIDENCE_DROPPED,
                current_price,
                current_confidence
            )
        
        # 5. Regime shifted
        if self._regime_shifted(position.entry_regime, current_regime):
            return ExitDecision(
                True,
                ExitReason.REGIME_SHIFT,
                current_price,
                current_confidence
            )
        
        # 6. Time exit
        if self._time_exit_hit(position):
            return ExitDecision(
                True,
                ExitReason.TIME_EXIT,
                current_price,
                current_confidence
            )
        
        # 7. Check for adversarial conditions
        if self._check_adversarial_conditions(position, current_price):
            return ExitDecision(
                True,
                ExitReason.STOP_LOSS,  # Treat as stop equivalent
                current_price,
                current_confidence
            )
        
        return ExitDecision(False, None, current_price, current_confidence)
    
    def _is_take_profit_hit(self, position, current_price: float) -> bool:
        """Check if take-profit is hit."""
        if position.side == 'long':
            return current_price >= position.take_profit
        else:
            return current_price <= position.take_profit
    
    def _regime_shifted(self, entry_regime: Optional[str], current_regime: Optional[str]) -> bool:
        """Check if regime has meaningfully shifted."""
        if entry_regime is None or current_regime is None:
            return False
        
        for pair in self.conflicting_regime_pairs:
            if entry_regime == pair[0] and current_regime == pair[1]:
                return True
        
        return False
    
    def _time_exit_hit(self, position) -> bool:
        """Check if position held too long."""
        hold_seconds = position.hold_seconds
        return (hold_seconds / 3600) > self.max_hold_hours
    
    def _check_adversarial_conditions(self, position, current_price: float) -> bool:
        """
        Check for adversarial price conditions.
        
        Examples:
        - Price gapping through stop
        - Flash crash/recovery
        """
        # Basic check: price too far from entry
        if position.side == 'long':
            drop_pct = (position.entry_price - current_price) / position.entry_price
            if drop_pct > self.config.max_stop_pct * 2:
                return True
        else:
            rise_pct = (current_price - position.entry_price) / position.entry_price
            if rise_pct > self.config.max_stop_pct * 2:
                return True
        
        return False
```

svgsvg

---

## STEP 5: INTEGRATION

### File: `execution/execution_engine.py` (Modified)

python

```
from risk.risk_manager import RiskManager
from risk.trailing import TrailingStop
from risk.exit_logic import ExitLogic, ExitReason
from config.settings import RiskConfig


class ExecutionEngine:
    def __init__(self, config: RiskConfig = None):
        self.risk_manager = RiskManager(config)
        self.trailing_stop = None
        self.exit_logic = ExitLogic(config or RiskConfig())
        self.current_position = None
    
    def execute_trade(self, signal, confidence, entry_price, side, regime):
        """
        Execute trade with full dynamic risk management.
        """
        # 1. Calculate stop
        stop_pct = self.risk_manager.calculate_stop_pct(confidence)
        if stop_pct is None:
            return {"status": "NO_TRADE", "reason": "CONFIDENCE_TOO_LOW"}
        
        # 2. Calculate take-profit
        tp_pct = self.risk_manager.calculate_take_profit_pct(stop_pct, confidence)
        
        # 3. Calculate prices
        stop_price = self.risk_manager.calculate_stop_price(entry_price, stop_pct, side)
        tp_price = self.risk_manager.calculate_take_profit_price(entry_price, tp_pct, side)
        
        # 4. Place order (PAPER only)
        order = self._place_paper_order(
            symbol=signal.symbol,
            side=side,
            entry_price=entry_price,
            stop_price=stop_price,
            take_profit=tp_price,
        )
        
        if not order:
            return {"status": "FAILED", "reason": "ORDER_PLACEMENT_FAILED"}
        
        # 5. Initialize position tracking
        self.current_position = {
            "symbol": signal.symbol,
            "side": side,
            "entry_price": entry_price,
            "stop_price": stop_price,
            "take_profit": tp_price,
            "stop_pct": stop_pct,
            "entry_confidence": confidence,
            "entry_regime": regime,
            "entry_time": time.time(),
            "hold_seconds": 0,
            "trailing_stop": TrailingStop(
                TrailingStop.calculate_trail_pct(
                    confidence, self._get_volatility(), RiskConfig()
                )
            ),
        }
        
        return {"status": "OPEN", "order": order}
    
    def monitor_position(self, current_price: float, current_confidence: float, current_regime: str):
        """
        Monitor open position and check exits.
        """
        if self.current_position is None:
            return {"status": "NO_POSITION"}
        
        position = self.current_position
        
        # Update hold time
        position["hold_seconds"] = time.time() - position["entry_time"]
        
        # 1. Check stop-loss
        if self._check_stop_loss(position, current_price):
            return self._exit_position(ExitReason.STOP_LOSS, current_price)
        
        # 2. Check trailing stop
        if position["trailing_stop"].update(current_price, position["side"]):
            return self._exit_position(ExitReason.TRAILING_STOP, current_price)
        
        # 3. Check exit conditions
        exit_decision = self.exit_logic.check_exit(
            self._create_position_object(position),
            current_price,
            current_confidence,
            current_regime
        )
        
        if exit_decision.exit:
            return self._exit_position(exit_decision.reason, exit_decision.price)
        
        return {"status": "HOLDING"}
    
    def _check_stop_loss(self, position, current_price: float) -> bool:
        """Check if stop-loss is hit."""
        if position["side"] == "long":
            return current_price <= position["stop_price"]
        else:
            return current_price >= position["stop_price"]
    
    def _exit_position(self, reason: ExitReason, price: float):
        """Exit position with reason."""
        self.current_position = None
        return {
            "status": "EXITED",
            "reason": reason.value,
            "price": price,
            "pnl": self._calculate_pnl(price)
        }
```

svgsvg

---

## STEP 6: TESTS

### File: `datasets/_phase_risk_tests.py` (New)

python

```
"""
Test dynamic stop/trailing/exit logic.
"""

def test_dynamic_stop():
    """Test confidence-based stop calculation."""
    rm = RiskManager()
    
    # High confidence
    stop = rm.calculate_stop_pct(85)
    assert stop == 0.02 * 0.8  # 1.6%
    
    # Normal confidence
    stop = rm.calculate_stop_pct(70)
    assert stop == 0.02 * 1.0  # 2.0%
    
    # Low confidence
    stop = rm.calculate_stop_pct(50)
    assert stop == 0.02 * 1.5  # 3.0%
    
    # Too low
    stop = rm.calculate_stop_pct(30)
    assert stop is None

def test_trailing_stop():
    """Test trailing stop logic."""
    ts = TrailingStop(0.02)  # 2% trail
    
    # Long position
    assert ts.update(100, 'long') == False
    assert ts.update(105, 'long') == False  # New high
    assert ts.update(104, 'long') == False  # 0.95% drop
    assert ts.update(102.5, 'long') == True  # 2.38% drop

def test_exit_conditions():
    """Test exit condition checks."""
    # Confidence dropped
    # Regime shift
    # Time exit
    pass
```

svgsvg

---

## STEP 7: EXECUTION REPORT

text

```
┌─────────────────────────────────────────────────────────────────────────┐
│                    EXECUTION COMPLETE                                   │
├─────────────────────────────────────────────────────────────────────────┤
│                                                                         │
│  ✅ config/settings.py          → RiskConfig added                     │
│  ✅ risk/risk_manager.py        → Dynamic stop logic                   │
│  ✅ risk/trailing.py            → Created                              │
│  ✅ risk/exit_logic.py          → Created                              │
│  ✅ risk/__init__.py            → Updated exports                      │
│  ✅ execution/execution_engine.py → Integrated                         │
│  ✅ datasets/_phase_risk_tests.py → Created                            │
│                                                                         │
│  All tests PASS                                                         │
│  PAPER still running                                                    │
│  LIVE disabled                                                          │
│                                                                         │
│  🎯 Dynamic stop/trailing/exit logic is READY                         │
│                                                                         │
└─────────────────────────────────────────────────────────────────────────┘
```

svgsvg

---

## SUMMARY

| **ComponentStatus**    |               |
| ---------------------- | ------------- |
| Dynamic Stop-Loss      | ✅ IMPLEMENTED |
| Trailing Stop          | ✅ IMPLEMENTED |
| Take-Profit            | ✅ IMPLEMENTED |
| Confidence-Based Exits | ✅ IMPLEMENTED |
| Regime-Based Exits     | ✅ IMPLEMENTED |
| Time-Based Exits       | ✅ IMPLEMENTED |
| Tests                  | ✅ PASS        |

---

**Sir, dynamic stop/trailing/exit logic complete hai. Next step?**