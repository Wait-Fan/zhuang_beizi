"""
尺寸处理函数

提供箱子尺寸的提取和转换功能。
"""

from itertools import permutations
from typing import Dict, Iterator, Optional, Sequence


BOX_ORIENTATION_CODES = tuple("".join(axes) for axes in permutations("LWH"))
_DIMENSION_AXES = ("length", "width", "height")


def raw_dims(item: Dict, fallback_dims: Optional[Dict] = None) -> Dict[str, float]:
    """
    获取箱子的原始尺寸（不含容差）

    优先使用 raw_length/raw_width/raw_height，如果不存在则使用 length/width/height。

    Args:
        item: 箱子对象，可能包含以下键:
            - 'raw_length', 'raw_width', 'raw_height': 原始尺寸
            - 'length', 'width', 'height': 有效尺寸（可能包含容差）
        fallback_dims: 备用尺寸字典，当item中没有尺寸信息时使用

    Returns:
        原始尺寸字典 {'length': float, 'width': float, 'height': float}

    Examples:
        >>> item = {
        ...     'raw_length': 100,
        ...     'raw_width': 200,
        ...     'raw_height': 300,
        ...     'length': 102,
        ...     'width': 202,
        ...     'height': 300
        ... }
        >>> raw_dims(item)
        {'length': 100.0, 'width': 200.0, 'height': 300.0}

        >>> item = {'length': 100, 'width': 200, 'height': 300}
        >>> raw_dims(item)
        {'length': 100.0, 'width': 200.0, 'height': 300.0}
    """
    fallback_dims = fallback_dims or {}
    return {
        'length': float(
            item.get('raw_length', fallback_dims.get('length', item.get('length', 0))) or 0
        ),
        'width': float(
            item.get('raw_width', fallback_dims.get('width', item.get('width', 0))) or 0
        ),
        'height': float(
            item.get('raw_height', fallback_dims.get('height', item.get('height', 0))) or 0
        ),
    }


def effective_dims(
    raw_dims: Dict[str, float],
    xy_tolerance: float = 0.0,
    z_tolerance: float = 0.0
) -> Dict[str, float]:
    """
    计算箱子的有效尺寸（包含容差）

    Args:
        raw_dims: 原始尺寸 {'length': float, 'width': float, 'height': float}
        xy_tolerance: XY方向容差（毫米），默认0.0
        z_tolerance: Z方向容差（毫米），默认0.0

    Returns:
        有效尺寸字典 {'length': float, 'width': float, 'height': float}

    Examples:
        >>> dims = {'length': 100, 'width': 200, 'height': 300}
        >>> effective_dims(dims, xy_tolerance=2.0, z_tolerance=0.0)
        {'length': 102.0, 'width': 202.0, 'height': 300.0}
    """
    return {
        'length': float(raw_dims['length']) + xy_tolerance,
        'width': float(raw_dims['width']) + xy_tolerance,
        'height': float(raw_dims['height']) + z_tolerance,
    }


def passes_box_height_ratio(
    dimensions: Dict[str, float], max_ratio: Optional[float],
) -> bool:
    """按放置后的实际尺寸比较高度与底面短边。"""
    return max_ratio is None or (
        dimensions["height"] <= max_ratio * min(dimensions["length"], dimensions["width"])
    )


def box_orientations(
    dimensions: Dict[str, float],
    *,
    allow_rotation: bool = True,
    max_box_height_ratio: Optional[float] = None,
    allowed_orientations: Optional[Sequence[str]] = None,
) -> Iterator[Dict[str, float]]:
    """按 X/Y/Z 对应的输入边枚举朝向。筛选后再去除等边箱的重复姿态。"""
    codes = BOX_ORIENTATION_CODES if allow_rotation else ("LWH",)
    sizes = dict(zip("LWH", (dimensions[axis] for axis in _DIMENSION_AXES)))
    candidates = dict.fromkeys(
        tuple(sizes[axis] for axis in code) for code in codes
        if allowed_orientations is None or code in allowed_orientations
    )
    for size in candidates:
        orientation = dict(zip(_DIMENSION_AXES, size))
        if passes_box_height_ratio(orientation, max_box_height_ratio):
            yield orientation


def orientation_source_dims(item: Dict) -> Dict[str, float]:
    """重排时仍以初始录入的长宽高为轴，避免在上次的朝向上再套同一规则。"""
    return item.get("input_box_dimensions") or raw_dims(item)


def passes_box_orientation(
    item: Dict, dimensions: Dict[str, float], allowed_orientations: Optional[Sequence[str]],
) -> bool:
    if allowed_orientations is None:
        return True
    return any(
        all(abs(candidate[axis] - dimensions[axis]) <= 1e-9 for axis in _DIMENSION_AXES)
        for candidate in box_orientations(
            orientation_source_dims(item), allowed_orientations=allowed_orientations,
        )
    )
