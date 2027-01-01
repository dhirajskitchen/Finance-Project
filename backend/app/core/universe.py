"""Training universe (symbol, name, sector): liquid US and Indian large caps.

Users can hold other tickers too; those get signals from the same model but are not used to train it.
"""

UNIVERSE: list[tuple[str, str, str]] = [
    ("AAPL", "Apple", "Technology"),
    ("MSFT", "Microsoft", "Technology"),
    ("NVDA", "NVIDIA", "Technology"),
    ("GOOGL", "Alphabet", "Communication Services"),
    ("META", "Meta Platforms", "Communication Services"),
    ("AMZN", "Amazon", "Consumer Discretionary"),
    ("TSLA", "Tesla", "Consumer Discretionary"),
    ("HD", "Home Depot", "Consumer Discretionary"),
    ("MCD", "McDonald's", "Consumer Discretionary"),
    ("NKE", "Nike", "Consumer Discretionary"),
    ("JPM", "JPMorgan Chase", "Financials"),
    ("BAC", "Bank of America", "Financials"),
    ("GS", "Goldman Sachs", "Financials"),
    ("V", "Visa", "Financials"),
    ("MA", "Mastercard", "Financials"),
    ("JNJ", "Johnson & Johnson", "Health Care"),
    ("UNH", "UnitedHealth", "Health Care"),
    ("PFE", "Pfizer", "Health Care"),
    ("LLY", "Eli Lilly", "Health Care"),
    ("XOM", "Exxon Mobil", "Energy"),
    ("CVX", "Chevron", "Energy"),
    ("PG", "Procter & Gamble", "Consumer Staples"),
    ("KO", "Coca-Cola", "Consumer Staples"),
    ("WMT", "Walmart", "Consumer Staples"),
    ("COST", "Costco", "Consumer Staples"),
    ("CAT", "Caterpillar", "Industrials"),
    ("BA", "Boeing", "Industrials"),
    ("UPS", "UPS", "Industrials"),
    ("DIS", "Disney", "Communication Services"),
    ("NFLX", "Netflix", "Communication Services"),
    ("AVGO", "Broadcom", "Technology"),
    ("ORCL", "Oracle", "Technology"),
    ("CRM", "Salesforce", "Technology"),
    ("AMD", "AMD", "Technology"),
    ("CSCO", "Cisco", "Technology"),
    ("INTC", "Intel", "Technology"),
    ("WFC", "Wells Fargo", "Financials"),
    ("MS", "Morgan Stanley", "Financials"),
    ("ABBV", "AbbVie", "Health Care"),
    ("MRK", "Merck", "Health Care"),
    ("TMO", "Thermo Fisher", "Health Care"),
    ("PEP", "PepsiCo", "Consumer Staples"),
    ("SBUX", "Starbucks", "Consumer Discretionary"),
    ("LOW", "Lowe's", "Consumer Discretionary"),
    ("GE", "GE Aerospace", "Industrials"),
    ("HON", "Honeywell", "Industrials"),
    ("NEE", "NextEra Energy", "Utilities"),
    ("LIN", "Linde", "Materials"),
    ("T", "AT&T", "Communication Services"),
    ("AMT", "American Tower", "Real Estate"),
    ("RELIANCE.NS", "Reliance Industries", "Energy"),
    ("TCS.NS", "Tata Consultancy Services", "Technology"),
    ("HDFCBANK.NS", "HDFC Bank", "Financials"),
    ("ICICIBANK.NS", "ICICI Bank", "Financials"),
    ("INFY.NS", "Infosys", "Technology"),
    ("HINDUNILVR.NS", "Hindustan Unilever", "Consumer Staples"),
    ("ITC.NS", "ITC", "Consumer Staples"),
    ("SBIN.NS", "State Bank of India", "Financials"),
    ("BHARTIARTL.NS", "Bharti Airtel", "Communication Services"),
    ("LT.NS", "Larsen & Toubro", "Industrials"),
]

SYMBOLS = {s for s, _, _ in UNIVERSE}


def market(symbol: str) -> tuple[str, str]:
    """(exchange, currency)"""
    return ("NSE", "INR") if symbol.endswith(".NS") else ("US", "USD")
