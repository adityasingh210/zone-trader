# Zone Trader v8 — kaunsa method sach mein kaam karta hai (asli data, imaandar test)

## 💰 Investment mode (bina stop-loss, lambe time ke liye) — app ka default mode
App mein left side sabse upar **🔀 Mode chuno**: *💰 Investment (SIP / ETFs)* ya *📈 Trading (swing)*.
Investment mein: amount bharo (default = aapka capital, jaise ₹2000) → units bharo (pehli baar 0) → **✅ Plan banao** →
table batata hai kaunse ETF ke kitne units lene hain (pura paisa unit-by-unit 20% target ki taraf lagta hai;
₹2000 → 1 NIFTYBEES + 1 JUNIORBEES + 1 BANKBEES + 2 GOLDBEES = ₹1,931). Broker mein **Delivery/CNC** chuno, MTF nahi.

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

## v14 (Dec 2026): Email alert, order CSV, live-drift banner
**Review debate (Gemini v14):** 4 chhote bugs ✅ (notify mein tz-aware `exit_time`, Telegram network error par crash
nahi + kitne parts gaye, drift mein NaN `r` nahi gina jaata, `size_col` mein text value) · Email ✅ · app mein `.env`
✅ · drift banner ✅ · orders CSV ✅ · journal ka 90-din artifact backup ✅.
**WhatsApp (CallMeBot) ❌:** unofficial third-party service — phone number + key URL mein jaate hain aur poora trade
digest ek anjaan server se guzarta hai. Telegram pehle se phone par alert deta hai.

**Email setup (3 line):**
1. Google Account → Security → 2-Step Verification ON → **App passwords** → 16 akshar ka password banao.
2. `.env` mein: `EMAIL_USER=aapka@gmail.com`, `EMAIL_APP_PASSWORD=<16 akshar>`, `EMAIL_TO=jisko bhejna (comma se kai)`.
3. Test: `python scan.py --watchlist watchlist_105.txt --capital 10000 --no-charts --notify` → `Email: sent`.
GitHub Actions ke liye wahi teen naam repo Secrets mein.

**App:** "Aaj ka plan" mein **📥 Aaj ke orders CSV** (Ticker, Strategy, Side, Order, Entry, SL, Target, Qty, Delivery/CNC).
Upar live-vs-backtest line; jab live result backtest se 2 SE neeche ho to laal 🚨 banner.

## v13 (Dec 2026): roz apne aap scan + Telegram digest + saaf UI
**Review debate (Gemini v13):**

| Point | Faisla | Kyun |
|---|---|---|
| `trade_sleeve` mein shorts filter | ✅ kiya (guard) | Abhi koi short nahi jaata tha (gate `allow_short_trades=False` par sirf longs deta hai), lekin guard sahi hai |
| `fill <= 0`/NaN guard, Sortino `std > 0` | ✅ kiya | Edge case |
| `size_col` NaN → 1.0 | ✅ pehle se tha | v12 mein hi `m == m and m > 0` |
| Worst year: saal-end se saal-end | ✅ sahi pakda | 1 Jan ka overnight gap chhoot jaata tha |
| Atomic write ka unique temp naam | ✅ kiya (`atomic_write`, mkstemp) | Ek hi `.tmp` naam par race ho sakti thi |
| `apply_splits` tz | ✅ dono taraf IST naive | Pehle sirf split date normalize hoti thi |
| "Delivery % ho sakta hai, `max()>100` check" | ❌ | `Delivery` sirf NSE `DLV_QTY` (quantity) se banta hai; `max()>100` jaisa andaaza galat stock par bhi galat faisla deta |
| `id(res)` → scan counter | ✅ kiya | `id()` purane object ka dobara mil sakta hai |
| Drift: "15 trades par negative = warning" | ❌ badla | Asli 2023–26 AI trades resample kiye: 15 trades **19% baar** kismat se negative aate hain (har 5 mein 1 false alarm). Hamara rule: 20+ trades aur live avg < backtest − 2 SE → false alarm ~2.4% |
| Open trades mein "Trailing" | ❌ | Trailing stop v10 mein test par fail hua; system mein hai hi nahi |
| Cron 3:45 PM IST | ➖ 4:15 PM | Yahoo ka final daily candle thoda baad aata hai |
| `st.tabs` → `st.segmented_control` | ✅ kiya | Sach: tabs har click par saare chalte hain; ab sirf chuna hua view |
| `load_holdings` par `@st.cache_data` | ❌ | 200-byte JSON padhna microseconds hai; cache se save ke baad purane units dikhne ka bug aata |
| Dark theme | ➖ | Pasand ki baat — ab computer ki light/dark setting follow hoti hai, Streamlit menu se badal sakte ho |
| ETF/SIP ko trading views mein milana | ❌ | Investment pehle se alag Mode hai — wahi saaf hai |

**Khud pakde bugs:** journal live trades ko backtest se alag rules par close karta tha (half-booking + breakeven nahi
lagta tha) — ab bilkul backtest jaisa. "Poora paisa ek nazar mein" table mein momentum stocks aate hi nahi the.

**Roz apne aap chalana (3 tareeke):**
1. **Telegram bot:** Telegram mein `@BotFather` → `/newbot` → token. Apne bot ko "hi" bhejo, phir browser mein
   `https://api.telegram.org/bot<TOKEN>/getUpdates` → `"chat":{"id":...}` = chat id. Project folder mein `.env` banao
   (`.env.example` copy karke) aur dono bharo. `.env` git mein nahi jaata.
   Test: `python scan.py --watchlist watchlist_105.txt --capital 10000 --no-charts --notify --dry-run` (sirf print).
2. **Windows (PC on rehna chahiye), ek baar Command Prompt mein:**
   `schtasks /create /tn ZoneTrader /sc weekly /d MON,TUE,WED,THU,FRI /st 16:15 /tr "cmd /c cd /d C:\Users\Aditya\Desktop\zone_trader && python scan.py --watchlist watchlist_105.txt --capital 10000 --no-charts --notify"`
   Linux/Mac cron: `15 16 * * 1-5 cd ~/zone_trader && python scan.py --watchlist watchlist_105.txt --capital 10000 --no-charts --notify`
3. **GitHub Actions (PC band ho tab bhi):** `.github/workflows/daily_scan.yml` — repo Settings → Secrets → Actions mein
   `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID` (aur/ya EMAIL_*) daalo. Capital: repo variable `CAPITAL` ya "Run workflow" input, default ₹50,000. Telegram aur Email dono na hon to sirf print karta hai.
   Roz ~7 PM IST (13:33 UTC) — GitHub ka time pakka nahi, kabhi ghanton late. Journal Actions cache mein rehta hai (repo mein commit nahi); price data har run par naya aata hai. Private repo: ~2,000 free minute/mahina, ek scan ~5–10 min.

**Digest mein:** market, momentum/zones paisa, aaj ke zone trades (entry/SL/target/qty/sector/jeet %), momentum list
(rebalance din), journal ke khule signals (abhi kitne R), haal mein band hue, live vs backtest. Breakout nahi (v12 ❌).

## v12 (Dec 2026): multi-alpha portfolio, sector cap, aur ek galti ka sudhaar
**Test kaise:** point-in-time universe (har din usi waqt ke top-500 liquid stocks, 1,269 stocks kabhi na kabhi), bonus/split
fix ke saath, ₹1 lakh, roz ka mark-to-market (Sharpe/Sortino/girawat asli roz ke utaar-chadhav se), charges + DP har trade par.
Har strategy ka apna paisa (sleeve) — ek rupaya do jagah kharch nahi ho sakta (code assert karta hai).

**Ek trade-order (AI score se):**

| Portfolio | Period | CAGR | Sharpe | Sortino | Max DD | Calmar | Sabse bura saal |
|---|---|---|---|---|---|---|---|
| Zones (sirf rules) | 2016–22 | 6.4% | 0.54 | 0.73 | −21.8% | 0.29 | −14.8% |
| Zones (sirf rules) | 2023–26 unseen | 0.8% | 0.13 | 0.15 | −23.5% | 0.03 | −10.4% |
| **Zones + AI gate** | 2016–22 | 7.6% | 0.66 | 0.95 | −18.0% | 0.42 | −2.4% |
| **Zones + AI gate** | 2023–26 unseen | 6.6% | 0.61 | 0.89 | −22.8% | 0.29 | −5.6% |
| Momentum (top 10, 12-1M) | 2016–22 | 18.3% | 0.74 | 1.01 | **−63.9%** | 0.29 | −24.2% |
| Momentum (top 10, 12-1M) | 2023–26 unseen | 25.9% | 0.92 | 1.21 | **−51.6%** | 0.50 | −27.9% |
| 52-week breakout | 2016–22 | −4.5% | −0.19 | −0.23 | −51.8% | — | −29.4% ❌ |
| 52-week breakout | 2023–26 unseen | −7.3% | −0.28 | −0.30 | −46.2% | — | −24.8% ❌ |
| Blend 33/33/33 | 2016–22 | 7.4% | 0.51 | 0.66 | −47.2% | 0.16 | −21.3% ❌ |
| Blend 30 zones/40 mom/30 bo | 2023–26 unseen | 12.5% | 0.69 | 0.85 | −37.9% | 0.33 | −15.7% ❌ |
| **50 zones / 50 momentum** | 2016–22 | 14.2% | 0.79 | 1.05 | −46.5% | 0.31 | −16.3% |
| **50 zones / 50 momentum** | 2023–26 unseen | 18.4% | 0.90 | 1.21 | −37.3% | 0.49 | −17.7% |

**12 alag trade-order par median** (5-stock portfolio kismat par bahut chalta hai):
zones+AI 6.5% (2016–22) / 11.1% (2023–26), girawat ~−18 to −24% · 50/50 zones+momentum **12.2% / 18.3%**, Sharpe 0.70 / 0.92,
girawat **−38 to −49%**.
**Correlation (roz ke returns):** zones–momentum 0.51, zones–breakout 0.27–0.30, momentum–breakout 0.45 — kuch diversification
hai, lekin 2020 jaise crash mein sab saath girte hain.

**Nateeja:**
- **Breakout portfolio ❌**: per-trade +0.10/+0.17R dikhta tha, lekin 5–20 slots ke portfolio mein random order par −14% se
  +11%/saal — median ~0. Jo trades slot mein aate hain woh average se kharab nikle. Blend mein nahi rakha.
- **50/50 zones + momentum**: return zones-akele se ~2x, Sharpe lagbhag same, **girawat 2x (−37 to −48%)**. Default 50%
  momentum slider waisa hi hai — jitni girawat seh sakte ho utna momentum rakho.
- **Size multiplier 0.5/1/1.5x → OFF (default)**: v11 mein maine "dono periods mein top-third ~2x" likha tha — usme ek
  chhoti galti thi (har saal ke thirds usi saal ke scores se bane = thoda future dekhna). Sahi walk-forward (har saal ke model
  ke apne cut-points, bilkul live jaisa): 2016–22 mein teeno buckets same (+0.127 / +0.128 / +0.142R), sirf 2023–26 mein
  fark. Rule ke hisaab se → band. Settings mein `use_ai_size` se on kar sakte ho.
- **Size cut-points OOS se banana (review ka sujhaav) ❌**: har saal ke model ka score-scale alag hota hai — OOS cut-points se
  kabhi 4%, kabhi 66% trades pass hote. Isliye same-model cut-points hi sahi.
- **Sector cap**: code hai (backtest + aaj ka plan, `max_sector_pct`), aur plan tab mein sector-wise breakdown + 30% warning.
  **Test nahi ho paya** — purane saalon ka sector data nahi hai. Isliye default OFF.
- **Splits**: Yahoo ka data pehle se split-adjusted hai → us par andaaza (ratio-gap) band. Dhan data par Yahoo ki asli
  split list lagti hai; sirf jab woh na mile tab ratio-gap andaaza. Apni CSV par andaaza chalta hai.
- Chhote fixes: per-thread HTTP session, Dhan master + data cache atomic write, size_col NaN/0 guard, ticker de-dupe helper.

## v11 (Dec 2026): dusre review ke fixes + "quant desk" upgrades — test karke
**Bugs theek kiye:** ETF price 0 hone par plan ka infinite loop · logistic model mein NaN crash (median imputer) aur
70/30 split mein purge · `RELIANCE` + `RELIANCE.NS` dono hon to ek hi baar scan · Dhan: shared HTTP session (429/5xx par
retry), scrip-master 1 din disk cache + thread lock · plan ke charts sirf "📈 Chart dekho" on karne par bante hain ·
chart HTML utf-8 · **AI model ab har run par same result deta hai** (pehle andar ka random validation split har baar
thoda alag picks deta tha).
**Bonus/split auto-fix:** research data mein 500 stocks mein 26 bonus/split adjust nahi the (jaise INFY 2015 1:1 bonus,
MOTHERSON 3 baar 1:2 bonus, SHRIRAMFIN 2025 1:5 split) — ek raat mein nakli 50–90% "crash", nakli zones aur nakli SL.
Ab agar gap kisi aam ratio (1.5, 2, 3, 4, 5, 10, 20) se 3% ke andar match kare to pichhle prices adjust hote hain.
Asli crash/demerger (ADANIENT 2015, VEDL 2026...) waise hi rehte hain.

**₹1 lakh, 5 stocks, 1% risk, charges sahit — 30 alag trade-order par median** (ek hi run par bharosa nahi: same edge par
5-slot portfolio ka result kismat se 1% se 11%/saal tak badal jaata tha):

| Setup | Period | CAGR | Sharpe | Max DD | Jeet | CAGR range (10%–90%) |
|---|---|---|---|---|---|---|
| Sirf rules | 2016–22 | 7.2% | 0.64 | −19.7% | 62% | 4.1 – 10.2% |
| Sirf rules | 2023–26 (unseen) | 2.5% | 0.27 | −26.4% | 62% | −1.0 – 6.0% |
| **AI gate** | 2016–22 | 11.5% | 1.00 | −14.6% | 65% | 9.2 – 14.6% |
| **AI gate** | 2023–26 (unseen) | 9.7% | 0.92 | −16.0% | 65% | 5.6 – 12.8% |
| AI gate + size 0.5/1/1.5x (v12: OFF, upar dekho) | 2016–22 | 12.3% | 1.06 | −13.8% | 65% | 9.8 – 15.7% |
| AI gate + size 0.5/1/1.5x (v12: OFF) | 2023–26 (unseen) | 9.1% | 0.90 | −13.3% | 65% | 5.3 – 12.2% |
| + drawdown 10% par size aadha | 2023–26 | 7.9% | 0.84 | −13.6% | 65% | ❌ nahi lagaya |

Per-trade (R): AI-picked unseen 2023–26 longs **65.3% jeet, +0.200R** (rules 62.0%, +0.116R). AI score ke top-third
setups ka avg R bottom-third se ~2x — ⚠️ v12 mein sahi walk-forward se check kiya: ye sirf 2023–26 mein sach hai, 2016–22 mein nahi.

**Test kiye, nahi lagaye:** market breadth (% stocks 50-DMA ke upar) AI feature — 2013–22 par koi fayda nahi (+0.131 →
+0.130R), sirf 2023–26 par → ❌ (kismat ho sakti hai) · drawdown-cut sizing ❌ · probability calibration: AI gate
"rank" use karta hai, calibration rank nahi badalta; app jo % dikhata hai woh pehle se asli walk-forward jeet % hai.
**Nahi kar paaye:** India VIX (data source nahi) · sector cap (sector list nahi; 5 stocks max aur 20% per stock pehle se) ·
volatility sizing pehle se hai (har trade ka size SL doori se = barabar risk, SL ≥ 2 ATR).
**Imaandar nichod:** ₹1 lakh par zones+AI ~9–12%/saal ka median, 13–16% girawat. 5-ETF investing (~16%/saal, −19%) abhi bhi
kam mehnat mein zyada deta hai.

## v10 (Dec 2026): code review ke fixes + jo idea test kiye
**Bugs theek kiye:** daily/intraday cache file takraav (`1d` vs `1d_5y`), UTC timestamps ab IST mein, market band hone ke baad
purana (adhoora din) cache dobara download hota hai, gap-down se SL ke neeche khule trades backtest se hataye (live scan bhi inhe
chhodta hai), risk=0 guard, expectancy 0.0 ko −9 maanne wala bug, "IN ZONE" tab nahi dikhata jab price zone chhoo ke 0.25R se zyada
bhaag chuka ho (tab LIMIT order), khaali scan par crash, AI walk-forward mein purge (sirf wahi trades jinka result saal shuru
hone se pehle pata tha).
**AI gate ka bada fix:** "achha aadha" chunne ki threshold long aur short ki alag-alag (pehle dono ki ek thi, isliye kamzor longs
bhi pass ho jaate the). 500 stocks, unseen 2023–26 longs: rules 61.9% jeet / +0.113R → **AI 64.7% jeet / +0.195R**
(purana gate +0.124R). Har saal ka test: 11 mein se 10 saal AI behtar.
**Test kiye, nahi lagaye (asli data par nuksaan/fayda nahi):**

| Idea | DEV 2013–22 avg R | Unseen 2023–26 avg R | Faisla |
|---|---|---|---|
| Base (rules) | +0.123 | +0.113 | — |
| Sirf jab Nifty > 200 EMA | +0.113 | +0.082 | ❌ kharab — zone buy girte market mein behtar chalte hain |
| Nifty 50EMA > 200EMA | +0.086 | +0.062 | ❌ |
| RS 6-mahine > Nifty | +0.128 | +0.146 | ➖ thoda behtar, trades aadhe; AI pehle se `rs` feature use karta hai |
| RVOL ≥ 1.5 | +0.093 | +0.198 | ❌ DEV mein kharab = kismat |
| ATR trailing stop (2–3 ATR) | +0.100 to +0.119 | +0.105 to +0.117 | ❌ fixed 2R target behtar |
| `auto_adjust=True` | — | — | ❌ nahi kiya: dividend-adjusted price par SL/entry asli order price se alag ho jaata |

**Speed:** data aur fundamentals 6 saath download (pehle ek-ek). Fundamentals 7 din cache (pehle se tha).
**App:** settings badalne par "dobara Scan karo" warning, Scan logs panel, equity chart seedha app mein, ₹ simulation sirf input
badalne par dobara.

## v8 ka nateeja (sabse zaroori)
Sab tests: asli NSE data, charges sahit, **point-in-time universe** (har din usi waqt ke top-500 liquid stocks — aaj ke
winners chun ke test karne wali galti hata di), 2023–26 data chhupa ke final test.

| Method | Jeet % | Avg/trade ya saal | Faisla |
|---|---|---|---|
| **Momentum (monthly, top 10, 12-mahine)** | ~55–58% mahine profit | **~15%/saal (2018–22), ~27%/saal (2023–26)** | ✅ sabse zyada return — lekin girawat 48–61% tak |
| **52-week high breakout** | ~34% | +0.09 to +0.17R | ✅ consistent |
| Zones high-win (GTF-style demand/supply) | **~60%** | +0.02 to +0.15R | ✅ kamzor lekin positive |
| RSI-2 dip buying | ~60% | ~0 (charges kha jaate) | ❌ |
| EMA pullback | ~39% | ~0 to +0.1R | ❌ kamzor |
| **Intraday zones (asli minute data 2017–20)** | 31–33% | **−0.01 to −0.19R (loss)** | ❌ |
| **Intraday opening-range breakout** | 38–49% | **−0.14 to 0 (loss)** | ❌ |

**10 mein 8 jeet + profit:** kisi bhi tested method mein nahi mila. 80%+ jeet sirf tab aati hai jab target bahut paas
aur SL bahut door ho — tab ek loss kai jeet kha jata hai aur charges ke baad kamai zero/negative. Jo 80–90% accuracy
bechte hain, unka asli hisaab aisa hi hota hai.

### ₹ mein: 50% momentum + 50% breakout/zones (charges sahit)
| Capital | Period | Avg mahina | Median mahina | Profit wale mahine | Sabse bura mahina | Sabse badi girawat |
|---|---|---|---|---|---|---|
| ₹1 lakh | 2018–22 | ₹950 | ₹1,070 | 58% | −₹20,300 | −41% |
| ₹1 lakh | 2023–26 | ₹1,930 | ₹1,200 | 54% | −₹15,500 | −35% |
| ₹3 lakh | 2018–22 | ₹4,250 | ₹4,290 | 63% | −₹67,000 | −34% |
| ₹3 lakh | 2023–26 | ₹5,550 | ₹2,950 | 57% | −₹60,300 | −38% |
| ₹6 lakh | 2023–26 | ₹11,360 | ₹8,340 | 59% | −₹1,22,000 | −39% |

**Har mahine fix paisa nahi aata** — ~40% mahine loss mein hote hain, aur kabhi ek mahine mein 15–20% tak gir sakta hai.
₹2–5k/mahina *average* ke liye ~₹2–4 lakh capital, aur 35–40% girawat sehne ki taiyaari chahiye.



## v7: kya mila (500 most-liquid NSE stocks, 2013–2026, ~36,000 backtest trades)
Rules 2013–2022 par banaye; **2023–2026 ka data chhupa ke rakha aur final test ek hi baar kiya.**

| Style | 2023–26 (unseen) jeet | Avg per trade | Kaise |
|---|---|---|---|
| **High-win + AI (default)** | **63%** (10 mein ~6) | +0.18R | Aadha 0.75R par book, baaki 2R tak, SL ≥2 ATR; AI apne "behtar aadhe" setups hi leta hai |
| High-win, bina AI | 61% | +0.11R | |
| Max profit | 29% (10 mein ~3) | +0.21R | Bade winners (4R tak) |

AI (gradient boosting) har saal sirf pichhle saalon se seekh ke test hua: **7 mein se 6 saal rules se behtar**, aur unseen 2023–26 mein bhi.
(105 stocks par AI fail tha — data kam tha. 500 stocks par kaam ka nikla.)

### ₹ mein asli simulation (charges sahit, ek saath limited stocks, 2023–26)
| Capital | Mode | Result |
|---|---|---|
| ₹2,000 | koi bhi | **Loss** — DP charge (₹14.75/sell) profit kha jata hai |
| ₹10,000 – ₹25,000 | High-win + AI | ~0 se +1.5%/saal — charges ke baad lagbhag kuch nahi |
| ₹1,00,000 (5 stocks, 1% risk) | High-win + AI | **~8–10%/saal**, 60% mahine profit, sabse bura girawat −15% |
| ₹1,00,000 | Max profit | ~11%/saal, lekin girawat −43% |

Kaunse trades milte hain is par kismat ka bada role hai: same rules, alag order mein trades lene par ₹1 lakh 3.9 saal mein ₹1.24–1.71 lakh tak gaya.
**Imaandar nichod:** system mein asli edge hai aur 10 mein ~6 trades profit dete hain, lekin chhote capital par kharche nahi nikalte.
₹1 lakh par bhi ye lagbhag ek achhe index fund jitna hai, zyada mehnat aur risk ke saath. Survivorship bias (aaj ke liquid stocks) ki wajah se asli result thoda kam ho sakta hai.



## App chalana (roz ka kaam)
1. Ek baar: `pip install -r requirements.txt`
2. Roz: **`run_app.bat` par double-click** (Windows) ya `streamlit run app.py` → browser mein app khulega.
3. Left side **Mode chuno**: Investment (SIP plan) ya Trading. Trading mein: capital, risk %, style → **Scan karo**.
4. **"Aaj kya karna hai"** tab: har stock ke liye — kitna ₹ / kitne shares, entry, SL, target, kitne din, aur step-by-step
   order instructions (abhi LIMIT BUY ya GTT order, kis price par, kab tak valid, fill ke baad OCO SL+target, time-exit ki date).
   "Kyun?" aur "Chart dekho" click karne par hi khulte hain.
5. Tabs: Watchlist (alert lagane wale stocks) · Sab stocks (advanced chart: zones, EMA 20/50/200, Volume, RSI, Delivery %,
   Weekly chart, fundamentals checklist) · System ka record (backtest + live journal) · Help.

Market ke time khologe to app **live price** use karta hai (aaj ki adhuri candle analysis mein nahi jaati — sirf "abhi zone mein hai ya nahi"
check ke liye), aur agar price SL ke neeche chala gaya ho to us setup ko hata deta hai.

## v6 mein naye rules ka test (asli data)
| Idea | Asli data par result | Faisla |
|---|---|---|
| 1R/1.5R/2R par SL entry par shift | Win rate kam hua, avg profit bhi kam (dono periods mein) | ❌ default mein nahi |
| 1.5R par aadha profit book | Win rate 31%→44%, avg kam | v7 mein behtar version: 0.75R par aadha + AI (upar dekho) |
| Delivery % filter | 2020 se pehle data nahi, baad mein consistent pattern nahi | ❌ sirf chart mein dikhta hai |
| Target 5R tak | Thoda behtar, lekin overfit ka risk | ❌ 4R hi rakha |

Seekh: "accuracy" (win %) aur "kamai" alag cheezein hain. Win % badhana aasaan hai (target paas rakho), kamai badhana mushkil.

## Paid cheezein — kya lena chahiye? (imaandar list)
| Cheez | Cost | Asar |
|---|---|---|
| **Zyada capital** (₹10,000+) | — | **Sabse bada asar** (tested): ₹2k ek stock ≈ +₹10/trade; ₹10k do stocks ≈ +0.19R (~₹50/trade); ₹25k ≈ +0.23R |
| Angel One SmartAPI | **free** | Live/intraday data reliable; swing accuracy same; intraday mode ka asli test possible |
| Dhan / Fyers Data API | ~₹499/mahina | Swing mein accuracy par ~0 asar (daily data wahi hai). ₹1 lakh se kam capital par mat lo |
| TrueData / GDFL jaise paid intraday feeds | monthly fees | Sirf intraday ke liye; abhi test nahi kiya |
| Survivorship-free data (delisted stocks) | paid | Profit nahi badhata — test ko zyada imaandar banata hai |
| TradingView / Screener premium | paid | Aapke dekhne ke liye; system ko zaroori nahi |

Koi bhi paid data "accuracy X% badha dega" — ye maine test nahi kiya, isliye promise nahi. Swing mein edge rules + discipline +
charges se bachne se aata hai, data ke paise se nahi.



## Asli data ka result (105 NSE stocks, 2013–2026) — pehle ye padho
System ko 105 bade NSE stocks ke 13 saal ke asli daily data (NSE ki official reports se) par test kiya:
- 2013–2022 par rules sudhaare, aur 2023–2026 ka data **chhupa ke rakha**. Final test usi par sirf ek baar kiya.

| | Purane rules (v4) | Naye rules (v5) |
|---|---|---|
| 2013–2022 avg per trade | +0.12R | **+0.26R** |
| 2023–2026 (unseen) avg per trade | +0.13R (2026 negative) | **+0.20R (har saal positive)** |
| Unseen period worst drawdown | −108R | **−45R** |
| Random din entry (same SL/target) | +0.04R | |

Kya badla (sab dono time-periods mein consistent the): mote zones (>1 ATR) hataye, range ke mehenge hisse mein buy band,
SL kam se kam 3% door (warna charges kha jaate hain), weekly-trend ka hard rule hataya (2018–22 mein nuksaan karta tha).

**Imaandar baatein:**
- Edge chhota hai: ~0.2R per trade. Win rate ~30% hai — 10 mein 7 trades SL hit karte hain, profit 3–4R wale winners se aata hai.
- **AI model asli data par consistent behtar nahi nikla** (kuch saal fayda, kuch saal nuksaan). Isliye ab decision
  past similar trades ke asli results se hota hai; AI sirf "experimental raay" dikhata hai.
- Swing short (supply zones) asli data par loss mein — isliye sirf SELL/AVOID info ke liye.
- Survivorship bias: aaj ke bade stocks par test hua (jo pichhle 10 saal mein bache aur bade hue). Asli result thoda kam ho sakta hai.
- Intraday mode asli intraday data par test **nahi** hua (free data nahi mila) — experimental.
- Testing ke dauraan 2 asli bugs pakde aur fix kiye: trend calculation mein future leak, aur gap-down fill par galat R.

## ₹2,000 jaise chhote capital ke liye (zaroor padho)
Delivery mein har sell par ~₹14.75 DP charge lagta hai (per stock per din). Asli trades par hisaab:

| Capital | Kitne stocks | Charges ke baad avg per trade |
|---|---|---|
| ₹2,000 | 3 | **loss** (−0.47R) |
| ₹2,000 | 2 | **loss** (−0.20R) |
| ₹2,000 | 1 | ~break-even (+₹10/trade) |
| ₹10,000 | 2 | +0.19R (~₹50/trade) |
| ₹25,000 | 3 | +0.23R (~₹98/trade) |

Isliye **"Aaj ka plan"** charges gin ke hi stocks chunta hai — ₹2,000 par ye 2–3 stocks nahi, zyada se zyada 1 dega,
aur 1% risk par shayad koi nahi (tab `--risk 5` ka option dikhata hai, jo zyada risky hai).

## Aaj ka plan (report ke top par)
`--capital` ke hisaab se: kaunsa stock, capital ka kitna %, kitne shares, entry/SL/target, kitne din rakhna,
SL lage to max loss ₹, target lage to profit ₹, average expected ₹ (charges ke baad). **"Kyun?"** click karne par reasons khulte hain.

## Data sources (multi-source)
| `--source` | Kya | Cost |
|---|---|---|
| `auto` (default) | Yahoo + NSE official data (GitHub: eod2_data) se closing price match. Fark >1% → "DATA CHECK KARO", trade nahi. Yahoo fail → NSE data | free |
| `nse` | Sirf NSE official data (weekly update — swing ke liye 5 din se purana hua to trade block) | free |
| `dhan` | Dhan Data API (`DHAN_CLIENT_ID`, `DHAN_ACCESS_TOKEN` env vars). Docs se likha, live test nahi | ₹499/mahina — ₹2,000 capital par **mat lo** |

Prices ab dividend-adjusted nahi (jaise exchange par trade hote hain), taaki entry/SL asli order price se match karein.


## Kya-kya support karta hai
| Cheez | Support | Note |
|---|---|---|
| **Swing / positional (delivery)** | ✅ default `--mode swing` | Daily entry, Weekly + Monthly confirm, din–hafte hold |
| **Intraday (cash)** | ✅ `--mode intraday` | 15-min entry, 1-hour + Daily confirm, buy **aur short dono**, 3:15 se pehle square-off |
| NSE / BSE stocks | ✅ | `RELIANCE` (NSE auto), `500325.BO` (BSE) |
| ETFs | ✅ | `NIFTYBEES`, `GOLDBEES`, `BANKBEES` |
| Index analysis | ✅ | `^NSEI`, `^NSEBANK` (sirf chart/zones; fundamentals nahi) |
| US stocks / crypto | ⚠️ technically chalega | `AAPL`, `BTC-USD` — Nifty filter `--no-index` ke saath chalao |
| F&O (futures/options) | ❌ jaan-boojh ke nahi | |
| Automatic order placing | ❌ jaan-boojh ke nahi | Signal deta hai, order aap khud lagate ho (SEBI algo rules + safety) |


Har stock ko **Monthly → Weekly → Daily** par dekhta hai, demand/supply zones mark karta hai,
pichhle 10 saal mein in rules ka **asli backtest** chalata hai, us data se ek **AI model** train karta hai,
aur phir har stock ke liye seedha bolta hai:

| Signal | Matlab |
|---|---|
| **BUY NOW** | Price abhi strong demand zone mein hai, sab filters pass. Delivery buy + SL lagao |
| **BUY LIMIT** | Price zone ke 5% andar. Entry price par limit order laga do |
| **WAIT FOR PRICE** | Setup achha, price door. Alert lagao, upar se mat kharido |
| **SELL / AVOID** | Price strong supply zone par, trend kamzor. Naya buy nahi; holding ho to exit/profit book socho |
| **NO TRADE** | Koi high-probability setup nahi. Paise mat lagao |

Har stock teen step mein judge hota hai: **1. Fundamentals** (company achhi hai?) → **2. Technical** (abhi sahi price/time hai?) → **3. Final decision**.
Kamzor company par chart setup aaye to bhi signal **AVOID (WEAK FUNDAMENTALS)** ho jata hai.

Saath mein: **win probability, kitne din hold, entry/SL/target, quantity**, aur "ye decision kyun" (har rule ke points).

> ⚠️ Probability = guarantee nahi. Backtest pichhla data hai. Pehle 2–3 mahine paper trading. Financial advice nahi hai.
> **Short selling** delivery (cash) mein overnight possible nahi — sirf intraday ya F&O mein. Isliye SELL signal ka matlab "avoid/exit" hai.

---

## Intraday — pehle ye padho
- SEBI ki study ke hisaab se **10 mein se 7 intraday traders** (equity cash) ne FY23 mein loss kiya. Intraday sabse mushkil game hai.
- Yahoo ka free data: 15-min sirf **pichhle 60 din**, 1-hour 2 saal. Isliye intraday backtest chhota hota hai, aur AI ko kam trades milte hain.
  Watchlist badi rakho (50+ liquid stocks).
- Yahoo ka intraday data thoda **delay** ho sakta hai. Asli intraday ke liye broker ka live feed (Kite/Fyers API) behtar hai.
- Costs intraday mein kam hain (~0.08% round-trip) par trades zyada → kharcha jaldi jud jata hai.
- **Market hours mein** chalao (9:30 ke baad, har 15 min). 2:45 ke baad naya trade nahi deta, sab 3:15 tak band.

## Har run ke saath behtar kaise hota hai (self-improvement)
1. **AI har run fresh train hota hai** — naya data aaya, naye trades jude, model update.
2. **Live track record (journal/)**: har run ke BUY/SHORT signals save hote hain. Agle runs mein naye prices se check
   hota hai — order fill hua? target laga ya SL? Report mein *"Live track record"* section. 30+ trades ke baad ye
   sabse imaandar number hai: system ne jo bola tha, us par asal mein kya hua.
3. **`--tune` (hafte mein ek baar)**: 36×4 settings combos (target kitna door, SL buffer, min R:R) try karta hai
   purane 70% data par, phir naye 30% (unseen) par check. Naye settings **tabhi save** hote hain jab dono hisso mein
   profit ho aur default se behtar ho. Warna default hi rehta hai (overfitting se bachav). Saved: `tuned_params.json`,
   agle runs khud use karte hain (`--ignore-tuned` se band).

## Roz ka routine
- **Swing**: market band hone ke baad (3:45 PM+) → `python scan.py --watchlist watchlist.txt` → report dekho → limit orders lagao.
- **Intraday**: market hours mein har 15 min → `python scan.py --mode intraday --watchlist watchlist.txt`.
- **Weekend**: `python scan.py --watchlist watchlist.txt --tune` (2–10 min).

## Setup aur chalana

```bash
pip install -r requirements.txt
python scan.py --watchlist watchlist.txt --capital 100000 --risk 1
```
Pehli baar data download hoga (2–5 min), phir usi din `data_cache/` se fast chalega. Roz market band hone ke baad (3:45 PM ke baad) chalao.

Options: `--tickers RELIANCE TCS`, `--min-prob 0.45`, `--min-rr 2.5`, `--csv-dir my_data`, `--refresh`, `--no-charts`.

## Output (`output/`)
- `report.html` — **yahi kholo.** Signals, backtest results, AI kitna bharosemand hai.
- `charts/<STOCK>.html` — Weekly + Daily chart, sab zones aur ENTRY/SL/TARGET lines.
- `charts/_equity.html` — backtest mein paisa kaise badha/ghata.
- `backtest_trades.csv` — har purana trade (Excel mein dekh sakte ho).
- `all_setups_today.csv` — aaj ke saare candidate setups, rejected wale bhi.

---

## Basics — pehle ye samjho (beginner)

**Candle**: ek din (ya hafte/mahine) ka Open, High, Low, Close. Green = upar band hua, red = neeche.

**Timeframe**: Monthly chart = bada picture (saalon ka), Weekly = mahino ka, Daily = dino ka.
Rule: *bade timeframe ki direction mein, chhote timeframe par entry.*

**Demand zone**: jahan price kuch din ruka (chhoti candles = "base") aur phir **zor se upar bhaga**.
Matlab wahan bade buyers (institutions) ke orders the. Price wapas aaye to wahan se phir upar jaane ka chance.
**Supply zone**: ulta — wahan se price zor se neeche gira; sellers baithe hain.

**Fresh zone**: jahan price bhaagne ke baad kabhi wapas nahi aaya. Pehli baar wapas aane par sabse strong hota hai
(bade players ke bache hue orders wahin hote hain). Har test ke baad zone kamzor hota hai.

**Trend**: Higher-highs + higher-lows = UP. EMA (average price line) upar ki taraf = UP.

**Stop-loss (SL)**: woh price jahan tum maan lete ho ki galat the aur nikal jaate ho. **Bina SL ke trade nahi.**

**R (risk unit)**: Entry − SL = 1R. Agar ₹1000 risk kiya aur ₹3000 kamaya = +3R.
**Reward:Risk 3** matlab har ₹1 risk par ₹3 ka target.

**Win rate vs profit**: 3R target wale system mein sirf 35–40% trades jeet kar bhi profit hota hai:
10 trades → 4 jeete (+12R) − 6 haare (−6R) = **+6R**. Isliye 90% win rate ke peeche mat bhaago.

**Expectancy**: ek trade se average kitna milega = p × reward − (1 − p) × risk. Positive = long term mein profit.

**Position sizing**: Quantity aisi ki SL hit hone par sirf capital ka 1% jaye. 10 loss lagatar bhi aaye to sirf ~10% gaya — game mein bane rahoge.

---

## Fundamentals — company achhi hai ya nahi

Technical batata hai **kab** kharidna hai, fundamentals batate hain **kya** kharidna layak hai.
Delivery mein aap company ke hisse-daar ho — isliye kamzor business mat pakdo.

| Group | Check | Rule | Matlab |
|---|---|---|---|
| Quality | ROE | ≥ 15% | Shareholders ke ₹100 par saal ka profit |
| Quality | ROCE | ≥ 15% | Poore lagaye paise (equity + karza) par return |
| Quality | Net margin | ≥ 8% | ₹100 sale mein kitna profit bachta hai |
| Safety | Debt/Equity | ≤ 1 | Karza apne paise se kam |
| Safety | Interest coverage | ≥ 3x | Profit se byaaj aaram se bhar sake |
| Safety | Current ratio | ≥ 1 | Saal bhar ke bills bharne layak assets |
| Safety | Profit mein | haan | Loss wali company = zyada risk |
| Growth | Sales growth (3 saal) | ≥ 10%/yr | Business bada ho raha hai |
| Growth | Profit growth (3 saal) | ≥ 10%/yr | Kamai badh rahi hai |
| Cash | Cash conversion | ≥ 0.8 | Kagazi profit asli cash mein aa raha hai |
| Cash | Free cash flow | 2 of 3 yrs + | Kharche ke baad cash bachta hai |
| Valuation | P/E | 0–40 | Bahut mehenga to nahi |
| Valuation | PEG | ≤ 2 | Growth ke hisaab se price theek |
| Size | Market cap | ≥ ₹5,000 cr | Chhoti companies zyada risky |

Banks/NBFC ke liye Debt/Equity, current ratio, cash flow checks skip hote hain (unka business hi udhaar ka hai), P/B check hota hai.
Score = pass hue checks ka weighted %: **STRONG ≥ 70, OK 50–69, WEAK < 50**. Red flags (loss, D/E > 2, byaaj nahi bhar pa rahi,
cash nahi aa raha, P/E > 80) mein se 2+ ho to WEAK.

**Data**: Yahoo Finance (free) se aata hai, 7 din cache. Indian stocks ke liye kabhi-kabhi data adhoora hota hai → "UNKNOWN".
Behtar data chahiye to Screener.in se numbers lekar `fundamentals.csv` banao (columns: `ticker,roe_pct,roce_pct,debt_to_equity,sales_cagr_3y_pct,profit_cagr_3y_pct,pe,...`
— poori list `output/fundamentals.csv` ke header mein) aur `--fundamentals-csv fundamentals.csv` do. Aapke numbers Yahoo ko override karenge.

**Imaandari**: Yahoo sirf *aaj* ke numbers deta hai, 5 saal pehle kya pata tha woh nahi. Isliye fundamentals backtest/AI mein nahi hain —
woh upar se ek safety filter hain. (Purane numbers se backtest karna "future dekh ke" test karna hoga.)

## System decision kaise leta hai (step by step)

```
Price data (10 saal)
   │
   ├─► 1. ZONES: har timeframe par base + explosive candle dhoondo  ─┐
   ├─► 2. TREND: Monthly/Weekly/Daily — UP / DOWN / SIDEWAYS         │
   │                                                                 ▼
   │   3. SETUP: fresh zone → entry (zone ka upar wala edge), SL (zone ke neeche),
   │            target (agla opposite zone, max 4R), confluence, curve location
   │            → RULE SCORE + reasons
   │
   ├─► 4. BACKTEST: pichhle 10 saal ka har aisa setup simulate karo
   │            (sirf us din tak ka data use karke — future ka data nahi)
   │            → har trade: jeeta/haara, kitne R, kitne din laga
   │
   ├─► 5. AI MODEL: in hazaron purane trades se seekho kaunse features jeetne
   │            se jude hain → aaj ke setup ki WIN PROBABILITY
   │
   ├─► 5b. MARKET: Nifty ka trend + stock Nifty se strong/kamzor (relative strength)
   │
   ├─► 6. FUNDAMENTALS: company STRONG / OK / WEAK / UNKNOWN (gate, upar dekho)
   │
   └─► 7. DECISION: rules pass? + probability ≥ 35%? + expectancy ≥ +0.15R? + fundamentals WEAK nahi?
                → BUY NOW / BUY LIMIT / WAIT / SELL-AVOID / NO TRADE
                → hold time = similar purane winners ko kitne din lage
```

### "AI" asal mein kya karta hai? (v5: experimental, decision mein use nahi hota)
Ye koi jaadu nahi — ek **logistic regression** model hai (machine learning ka sabse simple aur samajhne-layak model).
1. Har purane trade ke ~19 "features" nikaale jaate hain: weekly trend saath tha ya nahi, zone kitna fresh, leg-out candle kitni strong, Reward:Risk, Weekly/Monthly zone ke andar tha ya nahi, price range mein kahan tha, stock kitna volatile...
2. Har trade ka result pata hai (jeeta = 1, haara = 0).
3. Model har feature ko ek **weight** deta hai — jaise "weekly trend saath ho to +0.8, zone purana ho to −0.3".
   Aaj ke setup ke features × weights jod ke probability nikalti hai (0 se 100%).
4. **Imaandari ka test**: model ko sirf purane 70% trades par sikhaya jaata hai aur naye 30% par check kiya jaata hai jo usne kabhi nahi dekhe. Report mein yahi numbers dikhte hain. Agar AI ke chune trades rules-only se behtar nahi, to us par bharosa mat karo.

Report ke "AI ne kya seekha" section mein har weight plain Hinglish mein dikhta hai — black box nahi.

### Training kahan hoti hai? (koi "trainer" ya GPU nahi chahiye)
Training **aapke laptop par** hoti hai, har baar jab `python scan.py` chalate ho:
1. Script 10 saal ka data download karti hai → backtest se ~2,000–5,000 purane trades banti hain (yahi "training data" hai, har trade ka result pata hai).
2. Logistic regression sirf ~20 numbers (weights) seekhta hai. Ye normal laptop CPU par **1 second se kam** mein ho jata hai — GPU ki zaroorat nahi.
3. Isliye model hamesha aapki watchlist aur latest data par fresh train hota hai. Watchlist badi = zyada trades = behtar seekhna (50+ stocks achha hai).

### Testing jo maine kiya
- **No-lookahead tests (swing + intraday)**: kisi moment ka setup future data hata ke dobara banaya — bilkul same aana chahiye.
  Is test ne ek asli bug pakda (trend ki EMA length poore data ki lambai se choose ho rahi thi = future leak) — fix kiya.
- Intraday: har trade usi din band, 2:45 ke baad ki entries reject.
- Journal: signal record → agle run mein result check → same signal dobara record nahi.
- Unit tests: zone detection, zone toot-na, touch count.
- **No-lookahead test**: kisi din ka setup future data hata ke dobara banaya — bilkul same aata hai.
- **Random data test**: pure random price par system ne koi trade signal nahi diya (sahi — random mein edge nahi hota).
- **Planted-edge test**: jahan data mein trend ka edge daala, wahan AI ne pakda: unseen trades par rules-only −0.32R/trade vs rules+AI +0.84R/trade.

Asli NSE data par kitna kaam karta hai — ye aapke `report.html` ka backtest section batayega.
**Agar backtest negative aaye to us strategy se paisa mat lagao.**

---

## Rules badalna (`mtfscan/config.py`)
| Setting | Default | Kya karta hai |
|---|---|---|
| `risk_per_trade_pct` | 1.0 | ek trade mein capital ka kitna % risk |
| `min_rr` | 2.0 | isse kam Reward:Risk wale trade reject |
| `max_target_rr` | 4.0 | target kitna door tak (kam = zyada win rate, kam profit/trade) |
| `min_probability` | 0.35 | signal ke liye minimum win probability |
| `min_expectancy_r` | 0.15 | minimum expected profit per trade |
| `max_hold_bars` | 60 | itne trading din baad exit agar SL/target nahi laga |
| `only_fresh_zones` | True | sirf kabhi-test-na-hue zones |
| `cost_pct` | 0.25 | delivery ka total kharcha (STT, brokerage) |
| `use_fundamentals` | True | WEAK fundamentals par BUY block (`--no-fundamentals` se band) |

## Tests
```bash
python tests/test_engine.py
```
