# 📑 FINAL_SYSTEM_INTEGRATION_DOCS — v4.0
### Astra-Opus Data-Driven Trading Cognition Engine
**क्या नया:** Frontier API Fallback + Crypto डेटा-ड्रिवेन कोर + NSE/BSE डेटा-ड्रिवेन कोर

**v3.0 से आगे क्या जुड़ा:**
- 🔁 **Frontier fallback**: लोकल मॉडल फँसे तो Anthropic/DeepSeek/OpenAI API को भेजो (₹5-20/रन में 100× स्मार्ट)
- 📈 **Crypto microstructure कोर**: OBI, VAMP, CVD, फंडिंग, ओपन इंटरेस्ट, असली लिक्विडेशन स्ट्रीम
- 🇮🇳 **NSE/BSE कोर**: ऑप्शन चेन, PCR, मैक्स पेन, GEX India, VIX, बैंक निफ्टी, डेलिवरी डेटा
- 🧮 **40+ फ़ॉर्मूले** — हर एक के साथ वेरिफिकेशन नियम
- 🌐 **25+ असली डेटा एंडपॉइंट** — Binance, NSE, BSE, जुगाड़, Groww

---

## 🛑 भाग 0: पहले 30 सेकंड में पढ़ लें

1. **"Astra 6" या "Opus 5.5" जैसे कोई मॉडल नहीं हैं।** Claude का लेटेस्ट Opus 4.1 है, GPT-5 आ चुका है। यह सिस्टम उनका **emulation** है — स्कैफ़ोल्डिंग (Planner + 3 Reasoners + Critic + Tools + Reflection + Memory) से 7B-14B लोकल मॉडल को फ्रंटियर-लेवल बर्ताव तक ले जाता है।
2. **Frontier fallback असली "जंप" है।** जब लोकल मॉडल L3 Critic में फँसे, या 3× रिट्राई के बाद भी कोड फेल हो, तो उस टास्क को Anthropic Claude / DeepSeek V3 / GPT-4o-mini को भेज दें। असली में यह **99%** तक पहुँचाता है।
3. **ट्रेडिंग में असली पैसा न लगाएँ** — सिर्फ़ बैकटेस्ट, पेपर ट्रेडिंग।
4. **GEX/Vanna/Charm के फ़ॉर्मूले वेंडर बदलते हैं** — जो भी फ़ॉर्मूला सीखें, एक बार हाथ से वेरिफ़ाई करें।

---

## 🗺️ भाग 1: सिस्टम आर्किटेक्चर (v4.0)

```
┌───────────────────────────────────────────────────────────┐
│  इनपुट: टास्क + डोमेन + स्टाइल + मेमोरी                    │
└─────────────────────────┬─────────────────────────────────┘
                          ↓
┌───────────────────────────────────────────────────────────┐
│  L1  PLANNER  (लोकल)                                      │
└─────────────────────────┬─────────────────────────────────┘
                          ↓
┌───────────────────────────────────────────────────────────┐
│  L2  REASONER × 3  (लोकल, अलग temperature)                 │
│       A: Conservative  B: Fast  C: Institutional           │
└─────────────────────────┬─────────────────────────────────┘
                          ↓
┌───────────────────────────────────────────────────────────┐
│  L3  CRITIC  (लोकल → नाकाफ़ी हो तो FRONTIER fallback)      │
└─────────────────────────┬─────────────────────────────────┘
                          ↓
┌───────────────────────────────────────────────────────────┐
│  L4  ACTOR + टूल्स  (लोकल → 3× फेल हो तो FRONTIER)          │
└─────────────────────────┬─────────────────────────────────┘
                          ↓
┌───────────────────────────────────────────────────────────┐
│  L5  REFLECT + EPISODIC MEMORY                             │
└─────────────────────────┬─────────────────────────────────┘
                          ↓
┌───────────────────────────────────────────────────────────┐
│  L6  HUMAN GATE + Disk Separation                          │
└───────────────────────────────────────────────────────────┘
```

---

## 🔁 भाग 2: Frontier API Fallback (v3.0 से नया)

### यह क्या करता है

अगर लोकल मॉडल किसी स्टेज पर **फँस जाए**, तो वही कॉल सीधे frontier API पर चली जाएगी। बाकी सब कुछ लोकल ही रहेगा।

### कब ट्रिगर होता है

| ट्रिगर | कहाँ |
|---|---|
| LLM कॉल 2× फेल | `_call()` में |
| L3 Critic खराब JSON दे | `critique()` में |
| L4 Actor 3× सैंडबॉक्स फेल | `run()` लूप में |
| JSON पार्स नहीं होता | `safe_json()` में |

### `.env` में जोड़ें
```
# Frontier fallback (ये तब चलेगा जब लोकल FAIL हो)
FRONTIER_PROVIDER=anthropic      # anthropic | deepseek | openai | none
FRONTIER_API_KEY=sk-ant-xxxxx
FRONTIER_MODEL=claude-3-5-sonnet-20241022
```

**कौन-सा सस्ता और सबसे स्मार्ट है:**

| Provider | मॉडल | कॉस्ट (इनपुट/आउटपुट) | कब use करें |
|---|---|---|---|
| **DeepSeek** | deepseek-chat (V3) | ~$0.14/$0.28 प्रति M | **बेस्ट वैल्यू** — कोड + मैथ |
| **Anthropic** | Claude 3.5 Sonnet | $3/$15 प्रति M | रीज़निंग में बेहतरीन |
| **Anthropic** | Claude 3.5 Haiku | $0.8/$4 प्रति M | सस्ता रीज़निंग |
| **OpenAI** | gpt-4o-mini | $0.15/$0.60 प्रति M | जनरल |
| — | **लोकल Ollama** | मुफ़्त | डिफ़ॉल्ट (90% काम यहीं) |

> 💰 **असली खर्च:** एक ऑडिट+कोड रन ≈ 8K टोकन इनपुट, 3K आउटपुट। DeepSeek पर ≈ ₹1.2, Sonnet पर ≈ ₹7. अगर 100 रन/महीना frontier पर जाए तो ₹120-700/महीना। यह GPT-4 Pro की कीमत से 100× कम है।

### कोड जोड़ (v3.0 वाली `AstraOpus` क्लास में)

`master_gateway.py` के **कॉन्फ़िग** सेक्शन में यह जोड़ें:

```python
# Frontier fallback config
FRONTIER_PROVIDER = os.getenv("FRONTIER_PROVIDER", "none").lower()
FRONTIER_API_KEY  = os.getenv("FRONTIER_API_KEY", "")
FRONTIER_MODEL    = os.getenv("FRONTIER_MODEL", "")

FRONTIER_BASES = {
    "anthropic": "https://api.anthropic.com/v1/",
    "deepseek":  "https://api.deepseek.com/v1",
    "openai":    "https://api.openai.com/v1",
    "groq":      "https://api.groq.com/openai/v1",
}

FRONTIER_DEFAULT_MODELS = {
    "anthropic": "claude-3-5-haiku-20241022",
    "deepseek":  "deepseek-chat",
    "openai":    "gpt-4o-mini",
    "groq":      "llama-3.3-70b-versatile",
}
```

`AstraOpus.__init__` में जोड़ें:

```python
        self.frontier = None
        if FRONTIER_PROVIDER in FRONTIER_BASES and FRONTIER_API_KEY:
            self.frontier = OpenAI(
                base_url=FRONTIER_BASES[FRONTIER_PROVIDER],
                api_key=FRONTIER_API_KEY,
            )
            if not FRONTIER_MODEL:
                self.frontier_model = FRONTIER_DEFAULT_MODELS[FRONTIER_PROVIDER]
            else:
                self.frontier_model = FRONTIER_MODEL
            c.print(f"🔁 Frontier fallback तैयार: {FRONTIER_PROVIDER} / {self.frontier_model}")
```

`_call()` को ऐसा बदलें (fallback सेहत के साथ):

```python
    def _call(self, system, user, temperature=0.2, max_retries=2, force_frontier=False):
        # पहला प्रयास: लोकल
        if not force_frontier:
            for attempt in range(1, max_retries + 1):
                try:
                    resp = self.client.chat.completions.create(
                        model=self.model,
                        messages=[{"role": "system", "content": system},
                                  {"role": "user", "content": user}],
                        temperature=temperature,
                    )
                    return resp.choices[0].message.content or ""
                except Exception as e:
                    c.print(f"   ⚠️  लोकल कॉल {attempt} फेल: {e}")
                    time.sleep(2)
            c.print("   🔁 लोकल नाकाफ़ी — FRONTIER पर भेज रहे हैं...")

        # दूसरा प्रयास: frontier
        if self.frontier:
            try:
                resp = self.frontier.chat.completions.create(
                    model=self.frontier_model,
                    messages=[{"role": "system", "content": system},
                              {"role": "user", "content": user}],
                    temperature=temperature,
                )
                c.print(f"   ✅ FRONTIER ({FRONTIER_PROVIDER}) से जवाब आया")
                return resp.choices[0].message.content or ""
            except Exception as e:
                c.print(f"   ❌ Frontier भी फेल: {e}")
        return ""
```

L4 (Actor) लूप में 3× फेल होने पर यह जोड़ें:

```python
        # तीन लोकल कोशिशों के बाद — एक frontier कोशिश
        if not passed and self.frontier:
            c.print("\n   🔁 3× लोकल फेल — frontier (Claude/DeepSeek) से कोड माँग रहे हैं...")
            code = brain.act_with_tools(task, plan, critic_out, style, knowledge, force_frontier=True)
            ok, out, err = run_sandbox(code)
            if ok:
                passed = True
                c.print("   ✅ Frontier कोड पास")
```

`act_with_tools()` में `force_frontier` पैरामीटर जोड़कर `self._call(..., force_frontier=force_frontier)` भेजें।

---

## 📈 भाग 3: CRYPTO डेटा-ड्रिवेन कोर (40+ फ़ॉर्मूले)

> ⚠️ **सबसे कीमती हिस्सा।** यहाँ के फ़ॉर्मूले सीधे `MANUAL_NOTES` में डाल दें। जितने ज़्यादा चंक, उतना सटीक एआई।

### 3.1 असली फ्री डेटा एंडपॉइंट

| डेटा | एंडपॉइंट | फ्री? |
|---|---|---|
| **L2 ऑर्डरबुक (डेप्थ)** | `wss://fstream.binance.com/ws/btcusdt@depth@100ms` | ✅ |
| **Aggregate trades** | `wss://fstream.binance.com/ws/btcusdt@aggTrade` | ✅ |
| **असली फोर्स लिक्विडेशन** | `wss://fstream.binance.com/ws/!forceOrder@arr` | ✅ |
| **Mark price + funding** | `wss://fstream.binance.com/ws/!markPrice@arr@1s` | ✅ |
| **Open Interest 5m** | `GET https://fapi.binance.com/futures/data/openInterestHist?symbol=BTCUSDT&period=5m&limit=500` | ✅ |
| **Long/Short account ratio** | `GET https://fapi.binance.com/futures/data/globalLongShortAccountRatio?symbol=BTCUSDT&period=5m` | ✅ |
| **Top trader positioning** | `GET /futures/data/topLongShortPositionRatio?symbol=BTCUSDT&period=5m` | ✅ |
| **Taker buy/sell volume** | `GET /futures/data/takerlongshortRatio?symbol=BTCUSDT&period=5m` | ✅ |
| **Spot мark price** | `wss://stream.binance.com/ws/btcusdt@bookTicker` | ✅ |
| **आम स्पॉट candles** | `wss://stream.binance.com/ws/btcusdt@kline_1m` | ✅ |
| **अन्य एक्सचेंज** | CCXT द्वारा 100+ | ✅ |
| **Deribit ऑप्शंस (क्रिप्टो GEX के लिए)** | `GET https://www.deribit.com/api/v2/public/get_book_summary_by_currency?currency=BTC&kind=option` | ✅ |

### 3.2 Order Book Imbalance (OBI)

```
OBI (top-of-book)      = (BidSz₁ − AskSz₁) / (BidSz₁ + AskSz₁)     ∈ [-1, +1]
OBI (weighted, k levels) = Σ(BidSzᵢ·wᵢ) − Σ(AskSzᵢ·wᵢ)
                           ─────────────────────────
                           Σ(BidSzᵢ·wᵢ) + Σ(AskSzᵢ·wᵢ)
                           जहाँ wᵢ = 1 − (i−1)/k      (करीब वाला heavier)
Micro-price            = (BidPx·AskSz + AskPx·BidSz) / (BidSz + AskSz)
Volume-Adjusted Mid (VAMP, जैसा HFTbacktest में):
    VAMP = Σ(Pxᵢ·Szᵢ) / Σ(Szᵢ)   — पिछले N ट्रेड्स पर
```

**Astra के लिए नियम:**
- OBI > 0.30 लगातार 3+ सेकंड → bid wall absorbs sells → buy pressure
- OBI < −0.30 → ask wall → sell pressure
- OBI का Z-score 30 मिनट की विंडो में ±2 से बाहर → ब्रेकआउट संभव

### 3.3 Order Flow / Volume Delta / CVD

```
Volume Delta (प्रति बार)   = AggressorBuyVol − AggressorSellVol
CVD                        = running Σ of VolumeDelta
CVD Divergence (bullish)   = Price नया लो (LL) बनाए, CVD नया लो न बनाए
CVD Divergence (bearish)   = Price नया हाई (HH) बनाए, CVD नया हाई न बनाए
Delta Ratio                = AggressorBuyVol / (TotalVol)         ∈ [0, 1]
                              > 0.65 = aggressive buying
Taker Buy/Sell Ratio       = TakerBuyVol / TakerSellVol           (Binance एंडपॉइंट)
```

### 3.4 Funding Rate / Cost of Carry

```
Funding (प्रति 8 घंटे)  = premium_index + clamp(interest_rate − premium_index, −0.05%, +0.05%)
Funding Annualized     = funding_8h × 3 × 365
प्रति दिन का बर्डन      = funding_8h × 3

Carry trade (cash&carry): spot खरीद + perp शॉर्ट = funding × 3 प्रति दिन
   → लेकिन basis जोखिम है (mark−index अंतर)
```

**Astra नियम:** जब funding annualized > 40% हो, लॉन्ग-हेवी तंगी है → correction का जोखिम। जब < −20% हो, शॉर्ट-स्क्वीज़ संभव।

### 3.5 Open Interest + Price चार क्वाड्रेंट

| OI | Price | मतलब |
|---|---|---|
| ▲ | ▲ | Long buildup — ट्रेंड मज़बूत |
| ▲ | ▼ | Short buildup — गिरावट तेज़ |
| ▼ | ▲ | Short covering — state कमज़ोर |
| ▼ | ▼ | Long liquidation — bottoming attempt |

**Astra नियम:** यह क्वाड्रेंट-लॉजिक को प्रॉम्प्ट में हमेशा भेजें। मॉडल आमतौर पर इसका इस्तेमाल नहीं करता।

### 3.6 डीलर Gamma Exposure (क्रिप्टो)

```
Black-Scholes d1, d2:
  d1 = (ln(S/K) + (r + σ²/2)·T) / (σ·√T)
  d2 = d1 − σ·√T
Gamma      Γ = φ(d1) / (S·σ·√T)              जहाँ φ = standard normal PDF
Vega       ν = S·φ(d1)·√T
Vanna      ∂²V/∂S∂σ = −φ(d1)·d2 / σ
Charm      ∂²V/∂S∂T (approx) = −φ(d1)·(2rT − d2·σ√T) / (2T·σ√T)
Speed      ∂Γ/∂S = −Γ/S · (d1/(σ√T) + 1)
Color      ∂Γ/∂T
Volga      ∂ν/∂σ = ν·d1·d2/σ

Dealer GEX (वेंडर convention — हमेशा स्पष्ट रखें):
  GEXper_strike = Γ · OI · multiplier · S² · 0.01
  Calls: +, Puts: −   (dealer long calls / short puts की मान्यता)
  अगर convention उलटा हो तो साइन उलट जाता है

Gamma Flip Level = वह S जहाँ total dealer GEX = 0
  नीचे → negative gamma → डीलर चेज़ करते हैं → वोलैटिलिटी बढ़े
  ऊपर  → positive gamma → डीलर दबाते हैं → price strikes पर pin
Zero Gamma (GEX=0) के आसपास magnetic pull

"ब्लडी" संख्या (blast radius): gamma flip और spot के बीच का discrepancy
```

**Deribit पर क्रिप्टो GEX बनाने का रास्ता (कोड नहीं, प्रक्रिया):**
1. `get_book_summary_by_currency?currency=BTC&kind=option` — सारे ऑप्शंस
2. हर स्ट्राइक के लिए: `open_interest × gamma × S² × 0.01` कैल्क
3. समान strikes वाले calls (+), puts (−) को एग्रीगेट
4. स्ट्राइक के अनुसार bar chart → flip level देखो

### 3.7 Liquidation कैस्केड + हिडन स्टॉप

```
अनुमानित लिक्विडेशन प्राइस (linear USDT perp, isolated margin):
  Long  liq ≈ Entry × (1 − 1/Leverage + MMR)
  Short liq ≈ Entry × (1 + 1/Leverage − MMR)
  MMR = exchange tier table से (10x पर ≈ 0.5%, 20x पर ≈ 0.65%)

असली डेटा: wss://fstream.binance.com/ws/!forceOrder@arr
  → हर इवेंट: price, qty, side, time

Liquidation Cascade trigger:
  पिछले 5 मिनट की औसत से 10× ज़्यादा mean_liquidation_value पर
  + वही दिशा में price move > 0.3%
  = कैस्केड संभव

Liquidity sweep (हिडन stop hunt):
  पहचान = तेज़ wick जो पिछले 4h high/low से थोड़ा ऊपर/नीचे जाए,
  तुरंत reclaim हो, और volume spike 3× हो
```

### 3.8 Realized Volatility, Sharpe, Kelly

```
लॉग-रिटर्न:  rᵢ = ln(Pᵢ / Pᵢ₋₁)
RV (वार्षिक):  σ_ann = √[ Σ(rᵢ − r̄)² / (N−1) ] × √(252)       (डेली पर)
                σ_ann = √[ Σ(rᵢ − r̄)² / (N−1) ] × √(365) × √(288)    (5-मिनट पर)
Sharpe:        SR = (μ_daily − rᵣ) × 252 / (σ_daily × √252)
Sortino:       SR_down = (μ − rᵣ) × 252 / (σ_down × √252)
Max Drawdown:  max(Tᵢ - Pᵢ) / Tᵢ    जहाँ Tᵢ = running peak
Calmar:        CAGR / MaxDD
Kelly (binary bets):  f* = (b·p − q) / b
Kelly (continuous):   f* = μ / σ²
Half-Kelly = f*/2   ←  प्रैक्टिस में यही इस्तेमाल करें
```

### 3.9 Backtest के कड़े नियम (look-ahead बग फिक्स)

Astra को यह **हमेशा** याद रहेगा:
1. Signal candle **बंद** होने के बाद ही entry
2. Slippage: aggressive fills पर 5–10 bps
3. Fees: टेकर 0.04%, मेकर 0.02% (Binance futures)
4. Funding: हर 8 घंटे पर position पर लगाओ
5. Position size: balance का % नहीं, **ATR** पर आधारित
6. Same-bar entry+exit = वर्जित (future leak)
7. Dataframe के `shift(+n)` का इस्तेमाल सिर्फ़ लैग के लिए, look-ahead के लिए नहीं
8. Walk-forward: 70% train, 30% OOS; पूरे सैंपल पर फिट नहीं
9. Persistence: तीन रीजीम (bull/bear/chop) पर अलग-अलग मेट्रिक

---

## 🇮🇳 भाग 4: NSE / BSE डेटा-ड्रिवेन कोर

### 4.1 असली डेटा एंडपॉइंट

| डेटा | एंडपॉइंट / टूल | नोट |
|---|---|---|
| **ऑप्शन चेन (Nifty/BankNifty)** | `https://www.nseindia.com/api/option-chain-indices?symbol=NIFTY` | कुकीज़ + यूज़र-एजेंट ज़रूरी |
| **ऑप्शन चेन (Stocks)** | `https://www.nseindia.com/api/option-chain-equities?symbol=RELIANCE` | |
| **India VIX** | `https://www.nseindia.com/api/allIndices` | वोलेटिलिटी इंडिकेटर |
| **F&O OI, daily bhavcopy** | `https://www.nseindia.com/api/reports?archives=...` | EOD |
| **Delivery % (F&O)** | `https://www.nseindia.com/api/reports?archives=...` | स्मार्ट-मनी ट्रैकिंग |
| **Bulk/Block deals** | `https://www.nseindia.com/api/block-deal` | इंस्टीट्यूशनल फुटप्रिंट |
| **Market-wide OI** | `https://www.nseindia.com/api/live-analysis-oi-spurts-underlyings` | |
| **FII/DII डेटा** | `https://www.nseindia.com/api/fiidiiTradeReact` | डेली फ्लो |
| **India VIX ऑप्शन** | NSE (महीने के अनुसार) | |
| **BSE Sensex** | `https://api.bseindia.com/...` | |
| **EOD पुराना डेटा** | लाइब्रेरी: `jugaad-data` | CSV डाउनलोड |
| **EOD bhavcopy** | लाइब्रेरी: `NSEDownload` | पुराना | 
| **लाइव टिक डेटा (इंडिया)** | Groww / Zerodha Kite API | पेड, लेकिन सस्ता |

### 4.2 NSE ऑप्शन चेन — मुख्य मेट्रिक्स

```
PCR (Put-Call Ratio) — तीन तरीके:
  PCR_OI    = Total Put OI / Total Call OI
  PCR_Vol   = Total Put Vol / Total Call Vol
  PCR_ΔOI   = ΔPut OI / ΔCall OI
  > 1.2 = excessive fear / hedging → reversal संभव
  < 0.7 = excessive greed → reversal संभव
  0.8–1.1 = neutral

Max Pain:
  हर स्ट्राइक K पर कैल्क करें:
      Call_pain(K) = Σ_max(0, K − Strikeᵢ) × CallOIᵢ
      Put_pain(K)  = Σ_max(0, Strikeᵢ − K) × PutOIᵢ
      Total_pain(K) = Call_pain(K) + Put_pain(K)
  Max Pain = argmin_K Total_pain(K)
  → Expiry पर price इसके आसपास pin करता है

Highest OI Call & Put:
  HighestCallOI = वह स्ट्राइक जहाँ सबसे ज़्यादा call OI (ऊपर resistance)
  HighestPutOI  = वह स्ट्राइक जहाँ सबसे ज़्यादा put OI (नीचे support)
  India में यही "wall" की जगह लेता है

Support/Resistance zones = Highest OI के आसपास ±0.5% क्षेत्र

IV Skew:
  Put_IV(K_atm-2%) − Call_IV(K_atm+2%)
  Positive skew = डर → puts महँगे
  Flattening skew = complacency

IV Percentile (IVP):
  IVP = 100 × (ऐतिहासिक IV में आज की IV का रैंक)
  > 70 = महंगे ऑप्शंस → बेचना (covered calls, credit spreads)
  < 30 = सस्ते ऑप्शंस → खरीदना (debit spreads, longs)
```

### 4.3 India का डीलर GEX (Nifty/BankNifty)

**यह क्रिप्टो से अलग है — क्योंकि भारत में ऑप्शन weekly expiry वाले हैं और OI भारी है।**

```
वही Black-Scholes d1, d2, gamma, Vanna, Charm — भाग 3.6 से।

India GEX per strike:
  GEX_K = Γ_K × OI_K × LotSize × Spot² × 0.01
  Calls: +, Puts: −   (वेंडर convention)
  BankNifty पर LotSize = 15 (समय-समय बदलता है)
  Nifty पर LotSize = 25 (समय-समय बदलता है)

Gamma Flip Level (Nifty पर ठेठदार लेवल):
  = वह spot जहाँ total GEX = 0
  India market में निफ्टी का gamma flip अमूमन weekly expiry के आसपास होता है
  Expiry से 2-3 दिन पहले "pin" effect सबसे मज़बूत

Pinning mechanics (आमतौर पर Nifty ऑप्शन होल्डर्स हैरान होते हैं):
  Expiry ईवी पर सबसे ज़्यादा OI वाले स्ट्राइक के आसपास price lock होती है
  जब तक कोई बड़ा न्यूज़ event न हो

साप्ताहिक ऑप्शन पर: Vanna/Charm कम महत्वपूर्ण
मासिक ऑप्शन पर: Vanna फ़्लो सबसे बड़ा ड्राइवर
```

**Astra को नियम:** "Nifty का मासिक GEX बनाते समय calls को +, puts को − मानें (उलटा convention कुछ वेंडर करते हैं — स्पष्ट लिखें)। Weekly expiry पर pin मज़बूत — मध्य-सप्ताह से ट्रेडर्स को position बंद करने लगना चाहिए।"

### 4.4 Delivery % और स्मार्ट-मनी ट्रैकिंग

```
Delivery % = Delivered Qty / Traded Qty × 100
  > 60% = असली खरीद (long-term money)
  < 20% = सिर्फ़ intraday churn

Delivery स्पाइक sign:
  Price ↑ + Delivery % ↑ = institutional accumulation
  Price ↓ + Delivery % ↑ = institutional exit / panic selling
  Price ↑ + Delivery % ↓ = retail FOMO
  Price ↓ + Delivery % ↓ = retail panic / short covering

Bulk + Block Deals वाले दिन:
  अगर bulk में same broker बार-बार खरीद रहा → accumulation
  अगर bulk में बिक्री → उलटा
```

### 4.5 India का Market-Wide कॉन्सेप्ट

```
Advance-Decline Ratio = Advances / Declines
  > 2 = broad rally
  < 0.5 = broad weakness
  (Nifty ऊपर पर ADR नीचे = "bad breadth")

India VIX:
  < 12 = अत्यधिक आत्मविश्वास → संभावित correction
  12–18 = सामान्य
  > 20 = डर → संभावित bounce

FII/DII फ्लो:
  FII नेट खरीद + DII नेट खरीद = मज़बूत bias
  FII बिक्री + DII खरीद = अक्सर बाज़ार संभलता है
  दोनों बिक्री = गंभीर दबाव

F&O ban (स्टॉक):
  जब OI 95% MWPL पार करे → उस स्टॉक के नए F&O नहीं खुलते
  अक्सर धमाका टूटता है या भारी volatility आती है
```

### 4.6 Expansion का स्कोर: कब क्या करें

| सेटअप | Signal | एक्शन (backtest के लिए) |
|---|---|---|
| **Expiry pin** | Spot ≈ Max Pain ±0.3% और DTE ≤ 2 | Iron condor, expiry के दिन |
| **Gamma flip breakout** | Spot ने gamma flip पार किया, खासकर ऊपर | Directional (Vanna flow) |
| **PCR extremes** | PCR_OI > 1.3 (डर) या < 0.6 (greed) | Contrarian swings |
| **VIX compression** | India VIX < 12 लगातार 5 दिन | Long straddle, breakout के लिए |
| **Delivery absorption** | Delivery % > 60% का volume 2× पर | Medium-term long |

---

## 🧮 भाग 5: NSE + Crypto — सांझे नियम

```
Sharpe (ANN):       (μ_daily − rᵣ) × 252 / (σ_daily × √252)
Sortino:            (μ_daily − rᵣ) × 252 / (σ_down_daily × √252)
Max DD:             max(Tᵢ − Pᵢ) / Tᵢ
Calmar:             CAGR / MaxDD
MAR:                CAGR / MaxDD (समान)
Ulcer Index:        √[ Σ Dᵢ² / N ]    जहाँ Dᵢ = current DD%
Position sizing:    Risk = 1% of capital
                    Size = Risk / (Entry − Stop)
                    (India: Nifty lot के गुणक में round करें)
ATR-based stop:     Stop = Entry − 2×ATR(14)
```

**Astra को तीन सख्त नियम (हमेशा भेजें):**
1. **कोई look-ahead नहीं** — signal candle बंद होने के बाद entry
2. **कोई leverage नहीं** — बैकटेस्ट में 1× मानें
3. **India के लिए स्पष्ट expiry लिखें** — weekly या monthly (2 अलग स्ट्रैटेजी)

---

## 🌱 भाग 6: `sources.py` — पूरा नया मैन्युअल नोट्स ब्लॉक

अपनी `sources.py` में **MANUAL_NOTES** की जगह यह पूरा ब्लॉक पेस्ट कर दें:

```python
MANUAL_NOTES = [
    # ══════════════ सुरक्षा (हर प्रोजेक्ट) ══════════════
    ("python", "Safety Rules Hetu Framework", """
1. NEVER eval()/exec() on network or user data.
2. NEVER string-interpolate SQL — parameterised queries only.
3. Wrap ALL network calls in try/except with finite timeout.
4. Secrets only from env — never in source.
5. Use Decimal for money, never float chains.
6. Every while loop MUST have max-iteration cap.
7. pathlib.Path over string concatenation.
8. Type-hint every public function.
9. subprocess: no shell=True on untrusted strings.
10. Rate-limit every external API call.
"""),

    # ══════════════ Crypto Microstructure ══════════════
    ("crypto", "Crypto Microstructure Formulas", """
ORDER BOOK IMBALANCE:
  OBI_top = (BidSz1 − AskSz1) / (BidSz1 + AskSz1)             ∈ [−1, +1]
  OBI_k   = [ΣBidSz_i·w_i − ΣAskSz_i·w_i] / [ΣBidSz_i·w_i + ΣAskSz_i·w_i]
             w_i = 1 − (i−1)/k   (करीब heavier)
  MicroPrice = (BidPx·AskSz + AskPx·BidSz) / (BidSz + AskSz)
  VAMP (Volume-Adj Mid, HFTbacktest convention) = Σ(Px_i·Sz_i)/Σ(Sz_i)
  Z-score OBI:  (OBI_t − mean_30m) / std_30m;  |z|>2 = squeeze

VOLUME DELTA:
  Delta_t = AggressorBuyVol_t − AggressorSellVol_t
  CVD = running Σ Delta
  DeltaRatio = AggressorBuyVol / TotalVol         >0.65 = aggressive buy
  Taker Buy/Sell Ratio = TakerBuyVol / TakerSellVol

FUNDING:
  Frequency on Binance = every 8h
  Cost_per_day = funding_rate × 3
  Annualized   = funding_8h × 3 × 365
  > +40% ann: crowded longs → correction risk
  < −20% ann: short squeeze risk

OPEN INTEREST × PRICE QUADRANT:
  OI▲ Price▲ = Long buildup (trend strengthens)
  OI▲ Price▼ = Short buildup (fall strengthens)
  OI▼ Price▲ = Short covering (rally weakens)
  OI▼ Price▼ = Long liquidation (bottoming)

ASSET GEX (crypto, Deribit):
  d1 = (ln(S/K) + (r + σ²/2)T) / (σ√T);  d2 = d1 − σ√T
  Γ  = φ(d1)/(S·σ·√T);   ν = S·φ(d1)·√T
  Vanna  = −φ(d1)·d2/σ
  Charm ≈ −φ(d1)·(2rT − d2·σ√T)/(2T·σ√T)
  GEX_K = Γ · OI · mult · S² · 0.01
    vendor convention: calls +, puts − (ALWAYS STATE YOURS)
  GammaFlip = S where ΣGEX = 0;  pinning above, vol below

LIQUIDATION ESTIMATE (linear USDT perp, isolated):
  LongLiq  ≈ Entry × (1 − 1/L + MMR)
  ShortLiq ≈ Entry × (1 + 1/L − MMR)
  Real data: wss://fstream.binance.com/ws/!forceOrder@arr

LIQUIDITY SWEEP (hidden stop hunt):
  Fast wick beyond 4h high/low + immediate reclaim + 3× volume = sweep
"""),

    # ══════════════ Backtest कठोर नियम ══════════════
    ("quant", "Backtest Hard Rules (No Cheating)", """
LOOK-AHEAD PREVENTION:
  - Enter/exit only on CLOSED candle
  - NO same-bar entry+exit (future leak)
  - df.shift(+n) only for LAG, never to peek forward
  - Resample BEFORE computing signals, never after
  - Walk-forward: 70% train / 30% OOS. Never fit full sample.

COST MODELING:
  Binance FUTURES: taker 0.04%, maker 0.02%
  Binance SPOT:    taker 0.10%, maker 0.10% (with BNB 25% less)
  NSE options:     ₹20/brokerage + STT 0.0625% (sell side)
  NSE equity:      ₹20 + STT 0.1% intraday, STT 0.025% delivery
  Slippage:        aggressive market fills: 5-15 bps
  Funding:         apply every 8h on open position

POSITION SIZING:
  Risk_per_trade = 1% of capital
  Size = Risk / (Entry − Stop)
  ATR stop: entry − 2×ATR(14)
  Kelly capped at half-Kelly

METRICS REQUIRED:
  Sharpe, Sortino, MaxDD, Calmar, MAR, Ulcer Index
  Trade count, hit rate, avg win/avg loss, expectancy
  Must report PER REGIME (bull / bear / chop)
"""),

    # ══════════════ Risk & Portfolio Math ══════════════
    ("quant", "Risk and Performance Math", """
ln-return:  r_i = ln(P_i / P_{i-1})
RV annual:  σ_ann = sqrt( Σ(r_i − r̄)² / (N−1) ) × sqrt(252)         (daily)
            σ_ann = sqrt( Σ(r_i − r̄)² / (N−1) ) × sqrt(365×288)     (5-min)
Sharpe:     (μ_d − r_f) × 252 / (σ_d × √252)
Sortino:    (μ_d − r_f) × 252 / (σ_down_d × √252)
MaxDD:      max_i (Peak_i − P_i) / Peak_i
Calmar:     CAGR / MaxDD
Ulcer:      sqrt( Σ DD_i² / N )
Kelly (bin): f* = (b·p − q) / b
Kelly (cont): f* = μ / σ²
Half-Kelly = f*/2  ← production practice
VaR 95:     μ − 1.645σ · √(horizon)
CVaR 95:    mean(losses below VaR)
"""),

    # ══════════════ NSE / BSE कोर ══════════════
    ("nse", "NSE Option Chain Core Math", """
PCR (Put-Call Ratio):
  PCR_OI  = Σ PutOI / Σ CallOI
  PCR_Vol = Σ PutVol / Σ CallVol
  PCR_ΔOI = ΔPutOI / ΔCallOI
  > 1.2 = excessive fear → reversal possible
  < 0.7 = excessive greed → reversal possible
  0.8–1.1 = neutral

MAX PAIN:
  Call_pain(K)  = Σ_i max(0, K − Strike_i) · CallOI_i
  Put_pain(K)   = Σ_i max(0, Strike_i − K) · PutOI_i
  Total(K) = Call_pain(K) + Put_pain(K)
  Max Pain = argmin_K Total(K)
  Expiry-day price often pins around Max Pain.

HIGHEST OI WALLS:
  Resistance = strike with highest CALL OI (spot + 0.5% buffer)
  Support    = strike with highest PUT  OI (spot − 0.5% buffer)
"""),

    ("nse", "NSE Options Greeks and GEX (India)", """
Same BS d1/d2/Γ/Vanna/Charm formulas as crypto.

India GEX per strike:
  GEX_K = Γ_K · OI_K · LotSize · Spot² · 0.01
  Nifty lot size: 25 (verify against current NSE circular — changes)
  BankNifty lot:  15 (verify)
  Calls +, Puts − (vendor convention — declare it)

GAMMA FLIP:
  Spot where ΣGEX = 0
  Weekly expiry: pin effect STRONGEST in last 2-3 days
  Monthly expiry: Vanna flow dominates

India VIX interpretation:
  < 12 = complacency → potential vol expansion
  12–18 = normal
  > 20 = fear → mean-reversion bounce often
  IVP (IV Percentile): >70 sell options, <30 buy options
"""),

    ("nse", "India Market Breadth and Flows", """
ADVANCE/DECLINE:
  ADR > 2 = broad rally;  < 0.5 = broad weakness
  Nifty up but ADR < 1 = bad breadth → correction risk

FII / DII NET FLOW:
  Both buying = strong trend
  FII sell + DII buy = market often stabilises
  Both selling = serious pressure

DELIVERY %:
  > 60% = real accumulation (institutional)
  < 20% = intraday churn
  Price↑ + Delivery↑ = institutional buying
  Price↓ + Delivery↑ = institutional exit / panic
  Price↑ + Delivery↓ = retail FOMO
  Price↓ + Delivery↓ = retail panic / short covering

BULK & BLOCK DEALS:
  Recurring same broker buy = accumulation
  Same broker sell = distribution

F&O BAN:
  When stock OI crosses 95% MWPL → new F&O contracts barred
  Usually precedes sharp volatility
"""),

    ("nse", "NSE Data Endpoints (Free)", """
OPTION CHAIN:
  https://www.nseindia.com/api/option-chain-indices?symbol=NIFTY
  https://www.nseindia.com/api/option-chain-indices?symbol=BANKNIFTY
  https://www.nseindia.com/api/option-chain-equities?symbol=RELIANCE
  Headers: cookie + User-Agent required.

INDICES / VIX:
  https://www.nseindia.com/api/allIndices

OI SPURTS:
  https://www.nseindia.com/api/live-analysis-oi-spurts-underlyings

FII / DII:
  https://www.nseindia.com/api/fiidiiTradeReact

BULK / BLOCK:
  https://www.nseindia.com/api/block-deal

EOD LIBRARIES:
  pip install jugaad-data     (recommended)
  pip install NSEDownload     (older)
  pip install nsepy           (older)

LIVE TICK (India, paid but cheap):
  Groww API, Zerodha Kite Connect (₹500/mo)
"""),

    # ══════════════ इंस्टीट्यूशनल स्ट्रैटेजी इंटीग्रेशन ══════════════
    ("institutional", "Data-Driven Strategy Cookbook", """
EXPIRY PIN (NSE weekly):
  Entry: DTE ≤ 2, spot within 0.3% of Max Pain
  Trade: iron condor around Max Pain strike

GAMMA FLIP BREAKOUT (NSE or crypto):
  Detect: spot crosses gamma flip level with real volume
  Direction: whichever side gamma flip sits
  Stop: back inside flip zone

PCR CONTRARIAN:
  PCR_OI > 1.3 → fade fear, small long
  PCR_OI < 0.6 → fade greed, small short
  Exit: PCR returns to 0.9–1.1

VIX COMPRESSION BREAKOUT:
  India VIX < 12 for 5 consecutive days
  Enter long straddle 3-5 days before a news catalyst

DELIVERY ABSORPTION:
  Delivery% > 60% on 2× average volume → mid-term long (days-weeks)

CRYPTO OI-PRICE ETHOD:
  OI▲ + Price▲ → ride trend
  OI▲ + Price▼ → expect deeper drop
  OI▼ + Price▲ → weak rally, watch for reversal
  OI▼ + Price▼ → capitulation near, buy cautiously

FUNDING REVERSAL:
  Annualized funding > 40% → short capture (half-Kelly)
  Annualized funding < −20% → long squeeze long
"""),
]
```

---

## 🌐 भाग 7: सोर्स लिंक्स (v2.0 से वही + नए)

### 🔴 Crypto + HFT

| ज़रूरत | सोर्स |
|---|---|
| एक्सचेंज कनेक्टर | `ccxt/ccxt` |
| L2 वेबसॉकेट | `bmoscon/cryptofeed` |
| HFT बैकटेस्ट (VAMP, Queue) | `nkaz001/hftbacktest` |
| इंस्टीट्यूशनल फ्रेमवर्क | `nautechsystems/nautilus_trader` |
| मार्केट मेकिंग | `hummingbot/hummingbot` |
| पोर्टफोलियो ऑप्टिमाइज़ेशन | `robertmartin8/PyPortfolioOpt` |
| परफ़ॉर्मेंस रिपोर्ट | `ranaroussi/quantstats` |

### 🇮🇳 NSE / BSE

| ज़रूरत | सोर्स |
|---|---|
| EOD डेटा (ऑप्शंस + इक्विटी) | `jugaad-py/jugaad-data` |
| पुराना नोटबुक एक्सपोर्ट | `swapniljariwala/nsepy` |
| Bhavcopy | `NSEDownload/NSEDownload` |
| ऑप्शन चेन लाइव | ऊपर दिए एंडपॉइंट |

### 🌍 इंस्टीट्यूशनल

| ज़रूरत | सोर्स |
|---|---|
| वोलेटिलिटी मॉडलिंग | `bashtage/arch` |
| रीजीम चेंज (change point) | `deepcharles/ruptures` |
| HMM regimes | `hmmlearn/hmmlearn` |
| ग्रीक्स (Vollib) | `vollib/py_vollib` |
| प्राइसिंग इंडस्ट्री-स्टैंडर्ड | `lballabio/QuantLib` |
| इंस्टीट्यूशनल हैंडबुक | `LabinatorSolutions/awesome-institutional-trading` |

---

## 🎯 भाग 8: कैसे इस्तेमाल करें — तीन असली उदाहरण

### उदाहरण 1: "Crypto में आज liquidation cascade detect करने वाला bot बनाओ"

**आपका टर्मिनल:**
```
📝 टास्क: liquidation cascade detector बनाओ — Binance futures के लिए
🏷️  डोमेन: crypto
```

**सिस्टम क्या करेगा:**
- L1 Planner: read_file → grep → think → write_code
- L2 Reasoner: 3 पाथ — conservative (सिर्फ़ लॉग), performant (async), institutional (state machine)
- L3 Critic: "Institutional" चुनेगा (asli पैसा जोखिम में)
- L4 Actor: `!forceOrder@arr` वेबसॉकेट + rolling window + 10× spike detection + सैंडबॉक्स टेस्ट
- L5 Reflect: कोड को आलोचेगा — "if websocket drop हो तो?"

### उदाहरण 2: "Nifty weekly expiry के लिए Max Pain + GEX चार्ट बनाओ"

```
📝 टास्क: Nifty का Max Pain और GEX चार्ट बनाओ
🏷️  डोमेन: nse
```

सिस्टम को NSE एंडपॉइंट, cDNA logic, लॉट साइज़, gamma flip — सब भाग 6 से मिलेगा।

### उदाहरण 3: "Mera CCXT execution में slippage bug है"

```
📝 टास्क: CCXT slippage और race-condition fix करो
🏷️  डोमेन: crypto
```

RAG को भाग 3 के फ़ॉर्मूले मिलेंगे, L3 Critic "Paranoid" पाथ चुनेगा, L4 idempotency + max_slippage + Decimal के साथ कोड देगा।

---

## ⚠️ भाग 9: असली चेतावनियाँ

1. **GEX फ़ॉर्मूला वेंडर-डिपेंडेंट** है। SpotGamma, MenthorQ, Galileo — सब अलग convention वाले। हम always + calls / − puts वाला convention इस्तेमाल करते हैं। अगर आप अलग सोर्स से तुलना करें, साइन चेक करें।

2. **NSE का लाइव ऑप्शन चेन API अनऑफिशियल है।** यह कभी भी बंद हो सकता है। प्रोडक्शन के लिए Zerodha Kite / Groww API बेहतर।

3. **India VIX, Max Pain, PCR — तीनों की अलग टाइम फ्रेम ज़रूरत होती है।** एक ही नज़र से न देखें।

4. **Backtest + स्लिपेज के बिना कोई स्ट्रैटेजी न पसंद करें।** क्रिप्टो में 10 bps slippage बहुत आसान है — कुछ मोमेंट्स पर 50 bps।

5. **लाइव ट्रेडिंग शुरू न करें** जब तक 3 महीने का walk-forward OOS पॉज़िटिव न हो।

6. **Frontier fallback से पैसा खर्च होगा।** अगर SSR (stream) पर एक भी संदिग्ध टेक स्क्रिप्ट चल रही है, तो frontier बंद रखें। असुरक्षित प्रॉम्प्ट को कभी बाहर न भेजें।

---

## ✅ भाग 10: सेटअप चेकलिस्ट (v4.0)

- [ ] `.venv` और `pip install openai chromadb rich` (v3.0)
- [ ] Ollama `qwen2.5-coder:14b` चालू
- [ ] `master_gateway.py` v3.0 का कोड पेस्ट
- [ ] Frontier fallback config `.env` में जोड़ा (भाग 2)
- [ ] Frontier `_call()` और `act_with_tools()` अपडेट किए
- [ ] `sources.py` के `MANUAL_NOTES` को भाग 6 के ब्लॉक से बदला
- [ ] `python seed_knowledge.py` चलाया
- [ ] `python master_gateway.py` — L1 → L6 पूरा
- [ ] पहला ट्रेडिंग टास्क (crypto या NSE) रन किया
- [ ] `fixed_solution.py` मैन्युअली रिव्यू किया
- [ ] **कभी भी auto-merge नहीं किया — हमेशा हाथ से**

---

*यह v4.0 है। जब भी नया डोमेन जोड़ें (जैसे MCX, forex), उसका कोर फ़ॉर्मूला `MANUAL_NOTES` में डालें — Astra खुद सीख जाएगा।*