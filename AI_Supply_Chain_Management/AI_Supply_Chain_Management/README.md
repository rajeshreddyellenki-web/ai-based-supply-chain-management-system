# AI-Based Supply Chain Management System

A simple web application (Python + Flask + SQLite + scikit-learn).

## Features
- Dashboard with stock value, reorder alerts and pending orders
- Product / inventory management and sales entry
- Supplier management with ranking
- Purchase orders (receiving an order updates stock)
- AI demand forecasting for the next 14 days (Linear Regression)
- Automatic reorder point and order quantity suggestion

## How to run (Python 3.10 or newer)
1. Extract the ZIP and open a terminal in the project folder.
2. Install the libraries:   `pip install -r requirements.txt`
3. Start the app:           `python app.py`
4. Open in a browser:       http://127.0.0.1:5000

On macOS/Linux use `python3` / `pip3` if needed.

The database `supply_chain.db` is created on first run with sample data.
Delete that file to reset. Do this too if you reopen the demo days later, because
days without sales are treated as zero demand and will lower the forecast.

Run tests: `python -m unittest discover tests`

## Project structure
    app.py          web routes
    ai_model.py     forecasting, reorder logic, supplier ranking
    database.py     tables and sample data
    templates/      HTML pages
    static/         CSS
    tests/          automated tests

## How the AI part works
- **Forecast:** Linear Regression on the day number (trend) and weekday
  (weekly pattern). Accuracy is shown as Mean Absolute Error (MAE) on the
  most recent 14 days, which are held out for this check.
- **Safety stock** = 1.65 x error standard deviation x sqrt(lead time)
- **Reorder point** = forecast demand during lead time + safety stock
- **Order quantity** = demand for lead time + 7 days + safety stock
  - (current stock + pending orders), when stock is at or below the reorder point
- **Supplier score** = 60% rating + 40% delivery speed (a fixed formula,
  not machine learning)

## Limitations
- Sample sales data is randomly generated, not real.
- No user login; intended to run on your own computer.
- Days with no recorded sale count as zero demand.

## Possible future work
User login, CSV import of sales, more models (ARIMA, Random Forest),
delivery tracking, email alerts.
