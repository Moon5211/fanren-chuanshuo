"""同一本功法的累计常驻点数与运转栏。升级收益须在同一算法下相减。"""
from decimal import Decimal
import math
from struct import Struct


_BINARY32 = Struct("!f")


def _f32(value):
    return _BINARY32.unpack(_BINARY32.pack(value))[0]


def _root_ratio(percent):
    # 1.1.6 GongFaData.GetLingGengAddPercent converts _effect before division.
    return _f32(_f32(percent) / 100)


def skill_points(base, rank, root_percent):
    """返回逐重线性增长、未运转时的两种取整情景。

    base 为首重基础值，root_percent 填百分数（例如 420 代表加成 420%）。
    不受灵根加成的功法由调用方传 0。decimal 用十进制输入精确截断。
    float32 按历史 1.1.6 客户端 GetLingGengAdd 的单精度顺序截断。
    初值等于逐重增量仍为假设。已知两个值时请用 skill_running。
    """
    if type(base) is not int or base <= 0:
        raise ValueError("首重基础值须为正整数")
    if type(rank) is not int or not 1 <= rank <= 10:
        raise ValueError("功法重数须为 1 至 10 的整数")
    if (type(root_percent) not in (int, float) or root_percent < 0
            or (type(root_percent) is float and not math.isfinite(root_percent))):
        raise ValueError("灵根增幅须为非负有限百分数")

    raw = base * rank
    try:
        ratio = _root_ratio(root_percent)
        bonus = int(_f32(_f32(raw) * ratio))
    except OverflowError as exc:
        raise ValueError("数值超出单精度情景的计算范围") from exc
    # 对按十进制传入的小数百分比保留精确的截断边界。
    num, den = Decimal(str(root_percent)).as_integer_ratio()
    return {"decimal": raw + raw * num // (100 * den), "float32": raw + bonus}


def skill_running(initial, increment, rank, root_percent, *, work_value=5, max_rank=10):
    """历史 1.1.6 攻诀、心法的本重与下一重界面值。灵根加成 150% 填 150。

    initial、increment 分别是初值和逐重基础增量，须独立提供。
    running 是运转栏显示值。net_vs_passive 是这一本由常驻变运转的假设净增，
    additive 按运转栏额外叠加，replacement 按运转栏覆盖常驻。
    upgrade_gain 比较同一本书连续保持运转时的总属性变化，另列两栏各自差值。
    更换运转书时须扣掉原书的净增。未核实服务器采用哪种结算。
    """
    if type(initial) is not int or initial <= 0 or type(increment) is not int or increment < 0:
        raise ValueError("须分别提供正整数初值和非负整数逐重增量")
    if type(rank) is not int or type(max_rank) is not int or not 1 <= rank <= max_rank <= 10:
        raise ValueError("重数及上限须为 1 至 10 的整数，当前重数不能超过上限")
    if type(work_value) is not int or work_value <= 0:
        raise ValueError("运转倍率须为正整数")

    def panel(level):
        # GongFaData.get_baseEffect / get_nextEffect, then get_usedAddEffect /
        # get_nextUsedEffect. The running multiplier applies after truncation.
        raw = initial + (level - 1) * increment
        passive = skill_points(raw, 1, root_percent)["float32"]
        running = passive * work_value
        if running > 0xffffffff:
            raise ValueError("超出旧包功法属性的无符号整数范围")
        divisor = _f32(1 + _root_ratio(root_percent))

        def displayed_bonus(value):
            # UIGongFaTips.InitPanel IL_0158–0265 derives the bracket from the
            # displayed total, so it can differ from root_bonus * work_value.
            points = _f32(value)
            return int(_f32(points - _f32(points / divisor)))

        return dict(rank=level, raw=raw, root_bonus=passive - raw, passive=passive,
                    running=running, passive_root_display=displayed_bonus(passive),
                    running_root_display=displayed_bonus(running),
                    net_vs_passive=dict(additive=running, replacement=running - passive))

    current = panel(rank)
    following = panel(rank + 1) if rank < max_rank else None
    gain = None
    if following is not None:
        passive = following["passive"] - current["passive"]
        running = following["running"] - current["running"]
        gain = dict(passive=passive, running=running,
                    additive=passive + running, replacement=running)
    return dict(current=current, next=following, upgrade_gain=gain)
