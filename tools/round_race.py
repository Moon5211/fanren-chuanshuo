"""Compare existing solo-map quotes against one fixed reference map."""

if __package__:
    from .discovery import ALIASES
else:
    from discovery import ALIASES


def _area(name):
    if not isinstance(name, str) or not name.strip():
        raise ValueError("请指定非空地图名")
    return ALIASES.get(name.strip(), name.strip())


def compare_rounds(quotes, baseline, *, projections=None, areas=None,
                   input_maps=(), public_maps=None):
    """Read market_window results without repricing, interpolation or day rounding.

    Pass map_resources projections for material coverage. A bare quote supplies
    arithmetic only. In particular, it cannot establish sample completeness.
    """
    baseline = _area(baseline)
    if baseline == "库存":
        raise ValueError("轮数基准须为单张出窍地图")
    names = dict.fromkeys([baseline, *map(_area, quotes if areas is None else areas)])
    supplied = set(map(_area, input_maps))
    public = set(map(_area, public_maps or ()))

    def describe(name):
        quote = quotes.get(name)
        observed = projections.get(name) if projections is not None else None
        missing = observed.get("unobserved_targets") if observed is not None else None
        if name == "库存":
            source = "inventory"
        elif quote is None:
            source = "unobserved"
        elif name in supplied:
            source = "mixed" if name in public else "input"
        else:
            source = "public" if name in public else "unknown"
        return source, missing

    coverage = {name: describe(name) for name in names}

    def scenario(key):
        rows = {}
        for name, (source, missing) in coverage.items():
            timing = (quotes.get(name) or {}).get("by_round")
            item = (timing or {}).get(key) or {}
            n = item.get("rounds")
            if n is not None and (type(n) is not int or n < 0):
                raise ValueError("报价轮数应为非负整数")
            if source in ("inventory", "unobserved"):
                status = source
            elif missing:
                status = "partial"
            elif not timing:
                status = "no_round_quote"
            elif n is None:
                status = "unavailable"
            elif missing is None:
                status = "coverage_unknown"
            else:
                status = "observed_targets"
            rows[name] = dict(rounds=n, source_kind=source, status=status,
                              unobserved_targets=list(missing) if missing is not None else None,
                              minimum_contribution=item.get("minimum_contribution"),
                              rounds_per_day=(timing or {}).get("rounds_per_day"))

        reference = rows[baseline]
        base = reference["rounds"] if reference["status"] in ("observed_targets", "coverage_unknown") else None
        pace = reference["rounds_per_day"]
        if type(pace) is not int or pace <= 0:
            pace = None
        for row in rows.values():
            comparable = base is not None and row["status"] in ("observed_targets", "coverage_unknown")
            row["delta_rounds"] = row["rounds"] - base if comparable else None
            row["rankable"] = row["status"] == reference["status"] == "observed_targets"
        return dict(baseline_rounds=base,
                    strictly_faster_max_rounds=base-1 if base else None,
                    previous_day_end_max_rounds=((base-1)//pace)*pace if base and pace else None,
                    full_day_earlier_max_rounds=base-pace if base is not None and pace and base>=pace else None,
                    maps=rows)

    return dict(baseline=baseline, zero_contribution=scenario("zero_contribution"),
                budget=scenario("earliest"), scope=[
                    "同一套两级整批兑换，分别按零贡献和给定预算估算。差值为本图轮数减基准轮数，负数表示少刷。"
                    "按基准图日轮数区分少一轮、到前一日末、少一整天轮数。步时不同不等于实耗更短。",
                    "仅比较已有单图逐轮报价。缺目标材料样本时，已有轮数只作条件估计，不给差值。"
                    "缺逐轮报价时保留空值。未提供覆盖信息时仅算术对照，不排名。",
                    "public 为公开样本，input 为输入情景，mixed 为两者涉及同图。"
                    "rankable 只表示目标材料有观测、可在给定情景内比较。未测上游不计入，结果不能证明真实掉率高低。"])
