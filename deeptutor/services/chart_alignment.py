"""Categorical charts must retain the original label-to-value correspondence."""
import math


def chart_problem(config: dict) -> str:
    kind = config.get("type")
    if kind not in ("line", "bar", "pie", "doughnut", "radar", "polarArea"):
        return ""
    data = config.get("data")
    if not isinstance(data, dict) or not isinstance(data.get("datasets"), list) or not data["datasets"]:
        return "Chart.js data.datasets must be a non-empty array"
    labels = data.get("labels")
    for index, dataset in enumerate(data["datasets"]):
        values = dataset.get("data") if isinstance(dataset, dict) else None
        if not isinstance(values, list) or not values:
            return f"Chart.js dataset {index} needs non-empty data"
        # XY points and floating bars use their own coordinates.
        if any(isinstance(v, (dict, list)) for v in values):
            continue
        if not isinstance(labels, list) or len(labels) != len(values) or any(
            label is None or not str(label).strip() for label in labels
        ):
            return f"Chart.js dataset {index}: 每个数据点需要一个对应标签，缺测值请在原位置保留 null。"
        valid = False
        for value in values:
            if value is None:
                continue
            try:
                finite = not isinstance(value, bool) and math.isfinite(float(value))
            except (ValueError, TypeError, OverflowError):
                finite = False
            if not finite:
                return f"Chart.js dataset {index}: 数值必须是有限数字，不能用猜测值补齐。"
            valid = True
        if not valid:
            return f"Chart.js dataset {index}: 缺少可展示的数值。"
    return ""
