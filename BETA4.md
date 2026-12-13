# 2.0.0-beta.4 — Daily Grid + Home / EV

Existing cumulative configurations remain the default. Enable **Grid sensors reset daily at midnight** in integration options and choose Daily Peak/Offpeak for Grid. Add the four Home/EV daily entities and specify whether Home includes EV. All sensors must report energy and have Recorder long-term sum statistics; missing boundary statistics block the daily calculation instead of guessing. Today's live daily state is added to completed days. Do not enter manual opening readings in daily mode.

Home/EV costs are estimates using the Grid's weighted VT/NT costs, distribution and VAT; fixed charges stay separate. Categories must represent grid-supplied energy, not total solar + grid usage. Inconsistent readings produce an explicit error. Existing calculate_period service returns consumer_breakdown for ranges up to 62 days, using current tariffs (not verified historical tariffs). Existing archives are retained; rows ending within or after the active period are excluded from yearly totals. This does not fully reconcile older overlapping invoices.

Optional dashboard: dashboard/v2_advanced_view.yaml is a SINGLE view (not entire dashboard). Replace the example bill entity ID if needed.

Test on a staging HA installation before relying on monetary results.
