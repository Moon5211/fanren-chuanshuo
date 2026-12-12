"""同一本功法的累计常驻点数。升级收益须在同一算法下相减。"""
from decimal import Decimal
import math
from struct import Struct


_BINARY32 = Struct("!f")


def _f32(value):
    return _BINARY32.unpack(_BINARY32.pack(value))[0]


def skill_points(base, rank, root_percent):
    """返回逐重线性增长、未运转时的两种取整情景。

    base 为首重基础值，root_percent 填百分数（例如 420 代表加成 420%）。
    不受灵根加成的功法由调用方传 0。decimal 用十进制输入精确截断。
    float32 只是假设先把倍率和灵根增量各取一次单精度再截断的候选。
    该候选源于公开帖 693485218966798504 图 4，未获其他重数独立验证。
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
        ratio = _f32(root_percent / 100)
        bonus = int(_f32(raw * ratio))
    except OverflowError as exc:
        raise ValueError("数值超出单精度情景的计算范围") from exc
    # 对按十进制传入的小数百分比保留精确的截断边界。
    num, den = Decimal(str(root_percent)).as_integer_ratio()
    return {"decimal": raw + raw * num // (100 * den), "float32": raw + bonus}
