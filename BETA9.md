# Beta 9 — clear sensor names and full dashboard

- `sensor.evn_grid_today_vt` — EVN Grid Today VT
- `sensor.evn_grid_today_nt` — EVN Grid Today NT
- `sensor.evn_grid_today_vt_budget` — EVN Grid Today VT Budget
- `sensor.evn_grid_today_vt_remaining` — EVN Grid Today VT Remaining
- `sensor.evn_home_period_consumption` — EVN Home Period Consumption
- `sensor.evn_home_period_cost` — EVN Home Period Cost
- `sensor.evn_home_period_forecast` — EVN Home Period Forecast
- `sensor.evn_ev_charger_period_consumption` — EVN EV Charger Period Consumption
- `sensor.evn_ev_charger_period_cost` — EVN EV Charger Period Cost
- `sensor.evn_ev_charger_period_forecast` — EVN EV Charger Period Forecast

Existing entity and unique IDs are preserved. Initial new IDs may have suffixes if occupied or if multiple entries exist. Existing six Utility Meter sensors are inputs, not recreated; optionally rename only their display names to EVN Grid/Home/EV Charger Daily Peak/Offpeak. New outputs report unknown on unverified billing/allocation. No long-term statistics state class on new outputs; do not use them as replacement Energy Dashboard meters.

Four legacy entities retained for compatibility but disabled by default for new registry entries:
- sensor.fatos_previous_month_bill (duplicate previous billing period cost)
- sensor.fatos_previous_month_consumption (duplicate previous billing period consumption)
- sensor.fatos_last_30_days_consumption (currently None; calculator replacement)
- sensor.fatos_last_30_days_cost (currently None; calculator replacement)

Existing enabled entities are not forcibly disabled; inspect automations before disabling. No deletion or history rewrite. Other 15 original entities remain supported.

Full Raw configuration: dashboard/v2_dashboard.yaml starts with views:. Six native masonry views, no mandatory custom frontend cards. Single overview: dashboard/v2_overview_view.yaml. Classic Card Mod/ApexCharts view remains unchanged as optional. New trend graph collects history from installation; adjust IDs if renamed or suffixed. Calculator requires existing helpers and scripts; replace scripts with dashboard/ha_scripts.yaml or use dashboard/evn_package.yaml, not both. Fixed inclusive 30-day preset and previous-month end; invalid ranges and failed service calls produce an error. Legacy this-year preset retained but not displayed because 62-day limit.

Billing math, daily history recovery and archival logic are unchanged. Test on real HA before relying on monetary amounts.
