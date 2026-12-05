# Zone Trader — meri personal guide (sab zaroori baatein ek jagah)

> Probability hai, guarantee nahi. Ye financial advice nahi hai. Har trade mein stop-loss.

---

## 💰 Investment mode (bina stop-loss, lambe time ke liye) — app mein sabse upar
**5 ETFs mein barabar 20%:** NIFTYBEES (Nifty 50), JUNIORBEES (Next 50), BANKBEES (Bank), GOLDBEES (Gold), MON100 (Nasdaq 100).
Asli NSE ETF data par test (charges + DP sahit):

| Tareeka | 2012–26 | 2023–26 | Sabse badi girawat |
|---|---|---|---|
| Sirf Nifty hold | 12.6%/saal | 11.2% | −29% |
| **5-ETF barabar** | **~16%/saal** | **~21%** | **~−19%** |
| SIP ₹10k/mahina — 5-ETF | **16.3%** (₹17.3L → ₹61.9L) | | |
| SIP ₹10k/mahina — sirf Nifty | 11.9% (₹17.3L → ₹43.3L) | | |
| 200-DMA timing (girne par bahar) | 3.5–5.5%/saal **kam** | | girawat kam |

Rules: **har mahine SIP** · naya paisa jo ETF 20% se peeche ho usme · **rebalance sirf jab koi ETF 15% se kam / 25% se zyada** ho
(monthly rebalance jitna return, ~10x kam charges) · **stop-loss nahi**, girawat mein becho mat · nikalo jab goal ho.
Timing ("kab ghuse/nikle") ne return kam kiya; girawat mein double SIP se sirf ~0.1%/saal ka fark.
Nasdaq/Gold ki 2012–26 ki tezi is result mein shaamil hai — future mein kam ho sakta hai. Financial advice nahi.

## 1. Ek line mein nichod
- **Intraday mat karo**: asli minute data (2017–2020, 126 stocks) par har intraday strategy **loss/zero** mein rahi.
- **Swing karo**: **Momentum (monthly) + 52-week Breakout + Zones** ka mix asli data par positive raha.
- **10 mein 8 jeet + profit** kisi bhi tested method mein nahi mila. Sabse zyada jeet ~60% (zones high-win).
- **Capital chahiye**: ₹2,000 par charges sab kha jaate hain. **₹50k–1 lakh minimum**, ₹2–5k/mahina *average* ke liye **~₹3 lakh**.
- **Har mahine fix paisa nahi aata**: ~40% mahine loss mein; sabse bura girawat 35–40% (mix), momentum akela 48–61%.

---

## 2. Kya-kya test kiya (sab asli NSE data, charges sahit)
Data: NSE official daily reports (GitHub `BennyThadikaran/eod2_data`), 2013–2026.
Tareeka: 2013–2022 par rules banaye, **2023–2026 chhupa ke rakha**, final test ek baar.
**Point-in-time universe**: har din usi waqt ke top-500 liquid stocks (aaj ke winners chun ke test karne ki galti nahi).

| Method | Jeet % | Kamai | Faisla |
|---|---|---|---|
| Momentum monthly (top 10, 12-mahine, 200-DMA ke upar) | ~55–58% mahine + | ~15%/saal (2018–22), ~27%/saal (2023–26); girawat −48 to −61% | ✅ sabse zyada return |
| 52-week high breakout (volume 1.5x, exit close < EMA20) | ~34% | +0.09 to +0.17R/trade | ✅ consistent |
| Zones high-win (GTF-style demand/supply) | ~60% | +0.02 to +0.15R/trade | ✅ kamzor, positive |
| Zones max-profit | ~29% | ~+0.2R (survivorship-bias wale test mein) | ✅ option |
| RSI-2 dip buy | ~60% | ~0 | ❌ charges kha jaate |
| EMA pullback | ~39% | ~0 to +0.1R | ❌ |
| Intraday zones (15-min) | 31–33% | −0.01 to −0.19R | ❌ loss |
| Intraday opening-range breakout | 38–49% | −0.14 to 0 | ❌ loss |

AI (gradient boosting) filter: zones high-win par 500 stocks mein 7 mein se 6 saal behtar; 105 stocks par fail (data kam tha).
Testing mein pakde gaye bugs: trend calculation mein future leak, gap-down fill par galat R, dividend-adjusted prices — sab fix.

---

## 3. R kya hai?
**R = ek trade ka risk** (entry − stop-loss, shares ke saath ₹ mein).
Example: ₹1,000 risk → +0.15R = +₹150 average per trade, −1R = −₹1,000.
Capital × risk% = 1R. ₹1 lakh × 1% = ₹1,000. ₹2,000 × 1% = ₹20 (isliye chhote capital par kamai nahi dikhti).

---

## 4. Charges (kyun chhota capital fail hota hai)
- Delivery: STT 0.1% dono side + exchange + stamp + GST ≈ **0.25% round trip**
- **DP charge ~₹14.75 har sell par per stock per din** (Dhan: ₹12.5 + GST). ₹700 ki position par ye akela 2%.
- Intraday: DP nahi, chhoti trade par charges ~₹1–2 — lekin strategy hi loss mein thi.

Asli simulation (2023–26, 50% momentum + 50% breakout/zones):

| Capital | Avg mahina | Profit wale mahine | Sabse bura mahina | Max girawat |
|---|---|---|---|---|
| ₹2,000 | loss | — | — | — |
| ₹1 lakh | ~₹1,900 | 54% | −₹15,500 | −35% |
| ₹3 lakh | ~₹5,550 | 57% | −₹60,300 | −38% |
| ₹6 lakh | ~₹11,360 | 59% | −₹1,22,000 | −39% |

---

## 5. Kitna paisa lagaun
1. **Pehle 4 hafte: ₹0** — app roz chalao, journal asli result record karega.
2. Phir sirf woh paisa jo **2–3 saal na chahiye** aur **40% girne par bhi padhai/kharche na ruke**.
3. Shuru ₹25–50k (agar spare ho) → 3–6 mahine journal backtest jaisa chale to dheere badhao.
4. Kharche, fees, emergency ka paisa **kabhi nahi**.
5. Profit har mahine nahi, saal mein ek baar nikalo.

---

## 6. Roz / hafte / mahine ka routine
- **Roz (3:45 PM ke baad, 10–15 min)**: `run_app.bat` → Scan → Breakout tab + Zones plan → orders lagao.
- **Order fill hote hi**: OCO GTT (SL + target) lagao. SL kabhi neeche mat khiskao.
- **Breakout exit**: jis din CLOSE 20-EMA ke neeche, agle din becho.
- **Mahine ke aakhri 2–3 trading din**: Momentum tab → list se bahar wale becho, naye kharido.
- **Weekend**: `python scan.py --watchlist watchlist.txt --tune`, journal dekho.

---

## 7. Data sources
| Source | Kya | Cost |
|---|---|---|
| Yahoo Finance (`yfinance`) | default daily data, NSE real-time | free |
| NSE official via GitHub (`eod2_data`) | cross-check + fallback, weekly update | free |
| Angel One SmartAPI | live + intraday data (account chahiye) | free |
| Dhan / Fyers Data API | ~₹499/mahina — swing mein fayda nahi | paid ❌ |

Yahoo vs NSE closing price mein >1% fark → "DATA CHECK KARO", trade nahi.

---

## 8. GTF (Get Together Finance) ke baare mein
GTF demand & supply zones + multi-timeframe sikhata hai. Is repo ka zone engine wahi standard framework hai
(base + explosive candle, proximal/distal, fresh zones, HTF confluence, curve, trend). Unke exact paid rules public nahi —
notes milen to unhe code karke isi data par test kar sakte hain.

---

## 9. Kaise chalana hai
```bash
pip install -r requirements.txt
run_app.bat                      # Windows: double click (ya: streamlit run app.py)
python scan.py --watchlist watchlist.txt --capital 100000          # command line
python tests/test_engine.py      # tests
```
API tokens (Dhan/Angel) kabhi code ya repo mein mat daalo — environment variables mein rakho.

---

## 10. Imaandar limitations
- Test sirf aaj listed companies par (band hui companies ka data nahi) → asli result thoda kam ho sakta hai.
- Backtest pichhla data hai; future alag ho sakta hai.
- Intraday mode app mein hai lekin asli data par **loss** — sirf dekhne ke liye.
- Kaunse trades milte hain, us par kismat ka bada role: same rules se ₹1 lakh 3.9 saal mein ₹1.24–1.71 lakh tak alag-alag raha.
