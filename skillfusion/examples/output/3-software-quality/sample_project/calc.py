"""Tiny module with deliberate code-quality problems (SkillFusion example 3)."""


def safe_div(a, b):
    try:
        return a / b
    except:
        return None


def is_missing(value):
    return value == None


def add_item(item, items=[]):
    items.append(item)
    return items
