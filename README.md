# Stock Radar

A dashboard anyone can open from a link. It covers every stock on the NSE's main board and the 200 largest coins.

- **RSI lows:** how close each stock is to the lowest daily, weekly or monthly RSI it has ever had.
- **Find stocks:** type a condition in plain English, such as "weekly RSI below 40 and ROE above 15".
- **Stock analysis:** search any NSE stock for a score out of 100, a fair price, news and the reasons behind them.
- **My trades:** practise with dummy buys and sales. Each visitor's trades are saved only in their own browser. No real orders.

## How it works

Once a day, after the Indian market closes, GitHub reads the latest prices, accounts and headlines, analyses every stock and
publishes the pages. Nothing runs on a server. Find stocks and My trades run in the visitor's own browser, and nobody's questions or trades leave it.

To update it at once, open **Actions**, pick **Update the dashboard** and press **Run workflow**.

## Good to know

- Prices are from the last daily update, not live.
- The data is free: Yahoo Finance, Google News and the NSE's own lists. Some of it is late or wrong.
- Fair prices and scores for small companies rest on thinner figures, so trust them less.
- BSE-only stocks and the NSE's SME board are not covered.
- This is a starting point for your own research, not advice to buy or sell.

## Run it on a computer

```
pip install -r requirements.txt
python -m radar.publish out
```

Then add the `pyodide` files as in `.github/workflows/update.yml`, and open the folder with `python -m http.server -d out`.
