# Beta 2 – history recovery

Uses original configured cumulative VT/NT energy entities, not the integration's old monthly totals. On migration, recover completed cycles over up to 12 months and independently initialize the present cycle from Recorder or long-term hourly statistics. If a required boundary is missing, leave it unknown. No meter resets or fabricated zero values. Historical consumption uses reset-adjusted statistic sums when both boundaries exist. Reconstructed costs use the current configured tariff and are explicitly estimates; the actual EVN billing dates and past tariff changes need verification. If a historical period was already archived, do not create an overlapping record. Partial initial periods and unavailable history can remain gaps. The present cycle still requires usable opening and live readings.

The new native dashboard has Overview, Historiku, Cilësimet. Copy dashboard/v2_dashboard.yaml into a dedicated dashboard's Raw configuration editor (not the single-view editor). Uses existing Fatos entity IDs; no custom cards. The settings button opens Home Assistant integration settings. No direct access to the user's Recorder database from GitHub.

This is a beta; test on a backed-up Home Assistant installation. Unit tests for recovery helpers: python tests/test_history_recovery.py. Home Assistant runtime behavior has not been verified.
