"""Reset-aware consumption and allocation helpers."""
from math import isfinite

CONSUMER_KEYS = ("home_peak", "home_offpeak", "ev_peak", "ev_offpeak")
# Independent meters are not billing-grade matches to the utility meter.
METER_TOLERANCE_KWH = 5.0


def daily_total(completed, today):
    if not all(isfinite(v) and v >= 0 for v in (completed, today)):
        raise ValueError("Invalid daily energy reading")
    return completed + today


def allocate(grid, home, ev, includes_ev, bill, vat_percent):
    """Share variable grid costs by tariff, keeping fixed fees separate."""
    for pair in (grid, home, ev):
        if len(pair) != 2 or not all(isfinite(v) and v >= 0 for v in pair):
            raise ValueError("Invalid consumer readings")
    inclusive_shortfall = [max(0.0, e-h) for h,e in zip(home,ev)] if includes_ev else [0.0,0.0]
    if includes_ev:
        if any(v > METER_TOLERANCE_KWH + 0.000001 for v in inclusive_shortfall):
            raise ValueError("EV exceeds inclusive Home measurement by more than 5 kWh per tariff")
        home = [max(0.0,h-e) for h,e in zip(home,ev)]
    measured_home, measured_ev = list(home), list(ev)
    difference = [g-h-e for g,h,e in zip(grid,home,ev)]
    if any(v < -METER_TOLERANCE_KWH-0.000001 for v in difference):
        raise ValueError("Home + EV exceed grid import by more than 5 kWh per tariff; check topology or solar")
    # Keep measured consumption visible. Only the cost allocation is scaled
    # down when the independent meters together exceed the utility meter.
    # This prevents a small discrepancy from increasing the Grid invoice.
    factors = [g/(h+e) if h+e > g and h+e > 0 else 1.0
               for g,h,e in zip(grid,home,ev)]
    home = [h*f for h,f in zip(home,factors)]
    ev = [e*f for e,f in zip(ev,factors)]
    remaining = [max(0.0,v) for v in difference]
    total = sum(grid)
    vt_rate = bill["vt_cost"] / grid[0] if grid[0] else 0
    nt_rate = bill["nt_cost"] / grid[1] if grid[1] else 0
    network = bill["td_cost"] / total if total else 0
    multiplier = 1 + vat_percent / 100
    result = {}
    for name,pair,measured in (("home",home,measured_home),("ev",ev,measured_ev),("unallocated",remaining,remaining)):
        vt_cost = pair[0]*vt_rate
        nt_cost = pair[1]*nt_rate
        distribution = sum(pair)*network
        subtotal = vt_cost + nt_cost + distribution
        vat = subtotal * (multiplier-1)
        result[name] = {"vt_kwh":round(measured[0],3), "nt_kwh":round(measured[1],3),
                        "total_kwh":round(sum(measured),3),
                        "allocated_vt_kwh":pair[0], "allocated_nt_kwh":pair[1],
                        "allocated_total_kwh":sum(pair),
                        "vt_cost_mkd":round(vt_cost,2), "nt_cost_mkd":round(nt_cost,2),
                        "distribution_mkd":round(distribution,2), "vat_mkd":round(vat,2),
                        "cost_mkd":round(subtotal+vat,2),
                        "nt_share":round(100*measured[1]/sum(measured),1) if sum(measured) else None}
    fixed = round(bill["network_access_cost"]*multiplier + bill["municipal_tax_amount"],2)
    result["fixed_mkd"] = fixed
    result["rounding_mkd"] = round(bill["total_cost"]-fixed-sum(result[k]["cost_mkd"] for k in ("home","ev","unallocated")),2)
    result["measurement_estimated"] = True
    result["meter_tolerance_kwh_per_tariff"] = METER_TOLERANCE_KWH
    result["measurement_difference_kwh"] = {"vt":round(difference[0],3), "nt":round(difference[1],3)}
    result["allocation_scaled"] = any(f < 1 for f in factors)
    result["inclusive_shortfall_kwh"] = {"vt":round(inclusive_shortfall[0],3), "nt":round(inclusive_shortfall[1],3)}
    result["method"] = "weighted_grid_tariff_variable_cost_fixed_separate"
    return result


def nonoverlapping_history(records, active_start):
    """Prefer actual archived bills; retain excluded rows for reconciliation."""
    valid, excluded = [], []
    for r in sorted(records, key=lambda r: (
            bool(r.get("estimated")), r.get("period_start", "") or "",
            r.get("period_end", "") or "")):
        start, end = r.get("period_start"), r.get("period_end")
        if not start or not end or start > end or end >= active_start or any(
                start <= x["period_end"] and end >= x["period_start"] for x in valid):
            excluded.append(r)
        else:
            valid.append(r)
    return sorted(valid, key=lambda r: r["period_end"]), excluded


def project_allocation(grid, projected_grid, details, bill, vat_percent):
    if details.get("status") != "ok":
        return {"status": details.get("status", "needs_attention")}
    def project(name):
        return [details[name].get("allocated_"+key, details[name][key]) * target / actual if actual else 0
                for key, actual, target in zip(("vt_kwh","nt_kwh"), grid, projected_grid)]
    result = allocate(projected_grid, project("home"), project("ev"), False, bill, vat_percent)
    return {"status":"ok", "estimate":True, **result}
