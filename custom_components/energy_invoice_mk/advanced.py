"""Reset-aware consumption and allocation helpers."""
from math import isfinite

CONSUMER_KEYS = ("home_peak", "home_offpeak", "ev_peak", "ev_offpeak")


def daily_total(completed, today):
    if not all(isfinite(v) and v >= 0 for v in (completed, today)):
        raise ValueError("Invalid daily energy reading")
    return completed + today


def allocate(grid, home, ev, includes_ev, bill, vat_percent):
    """Share variable grid costs by tariff, keeping fixed fees separate."""
    for pair in (grid, home, ev):
        if len(pair) != 2 or not all(isfinite(v) and v >= 0 for v in pair):
            raise ValueError("Invalid consumer readings")
    if includes_ev:
        if any(e > h + 0.001 for h,e in zip(home,ev)):
            raise ValueError("EV exceeds inclusive Home measurement")
        home = [max(0,h-e) for h,e in zip(home,ev)]
    remaining = [g-h-e for g,h,e in zip(grid,home,ev)]
    if any(v < -0.01 for v in remaining):
        raise ValueError("Home + EV exceed grid import; check topology or solar")
    remaining = [max(0,v) for v in remaining]
    total = sum(grid)
    vt_rate = bill["vt_cost"] / grid[0] if grid[0] else 0
    nt_rate = bill["nt_cost"] / grid[1] if grid[1] else 0
    network = bill["td_cost"] / total if total else 0
    multiplier = 1 + vat_percent / 100
    result = {}
    for name,pair in (("home",home),("ev",ev),("unallocated",remaining)):
        cost = (pair[0]*vt_rate + pair[1]*nt_rate + sum(pair)*network)*multiplier
        result[name] = {"vt_kwh":round(pair[0],3), "nt_kwh":round(pair[1],3),
                        "total_kwh":round(sum(pair),3),"cost_mkd":round(cost,2)}
    fixed = round(bill["network_access_cost"]*multiplier + bill["municipal_tax_amount"],2)
    result["fixed_mkd"] = fixed
    result["rounding_mkd"] = round(bill["total_cost"]-fixed-sum(result[k]["cost_mkd"] for k in ("home","ev","unallocated")),2)
    result["method"] = "weighted_grid_tariff_variable_cost_fixed_separate"
    return result
