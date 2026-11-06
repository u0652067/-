"""Universe thresholds as code constants. A leaf module: research must not import the configuration, and a research
parameter must not change because somebody edited a .env file."""
MIN_AVG_TURNOVER_TWD = 10_000_000.0  # 20-day average traded value
MIN_PRICE_TWD = 10.0
