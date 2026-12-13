# Energy Invoice MK 2.0 beta 1

**Do not install over production without a Home Assistant backup.** This is a development beta, not a HACS release. Keep existing integration and entity registry.

1. Open Settings → Devices & services → Energy Invoice MK → Configure.
2. Choose actual current period start and optional end from your EVN invoice; select monthly reset day, automatic reset, rates, target block and VT share.
3. Supply both opening meter readings in kWh if Recorder lacks the midnight readings. These must match the configured cumulative sensors, not a different physical meter scale.
4. Dashboard: use dashboard/lovelace_energy.yaml as a view; adjust entity IDs. No ApexCharts or card-mod needed.
5. If billing_status is needs_attention, inspect billing_error; do not reset physical meters.

Current cost uses elapsed billing days; forecast and budget use planned full period. The stored period is authoritative and rollover requires boundary readings. A missing or decreasing counter is not silently reset. Old months cannot be reconstructed if Recorder purged data; reconcile using actual invoices and opening readings. Existing archive entries are retained. Historical multi-period reconstruction and rate changes inside a billing period are not yet implemented. Year totals include only archived periods and the current period; last-30-day totals intentionally unavailable until accurate reconstruction is implemented. PDF export is an estimate, not an official bill, and output under www may be accessible without authentication. No Home Assistant runtime validation has been performed in this commit.

Pure calendar tests: python tests/test_billing_calendar.py
