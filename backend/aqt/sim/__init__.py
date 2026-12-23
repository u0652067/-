"""PHASE 3 simulated trading engine. SIMULATION ONLY: nothing here talks to a broker or moves real money.

Rhythm (no licensed real-time feed): decide after the T close (18:00, only data with available_at <= then),
fill at the T+1 open with the same cost and fill rules as the PHASE 2 backtest engine.
"""
