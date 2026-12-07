"""Resolve stored choice codes within their own list."""
import re


def choice_code(group, code, labels):
    """Use an exact code first, then a unique integral spelling from the same list."""
    if (group, code) in labels:
        return code
    integral = re.fullmatch(r'(-?(?:0|[1-9][0-9]*))(?:\.0+)?', code)
    if group is None or not integral:
        return None
    equivalent = re.compile(re.escape(integral[1]) + r'(?:\.0+)?')
    candidates = [value for name, value in labels if name == group and equivalent.fullmatch(value)]
    return candidates[0] if len(candidates) == 1 else None
