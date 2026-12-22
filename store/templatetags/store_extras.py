from django import template

register = template.Library()


@register.filter
def rupiah(value):
    """Format an integer/numeric value as Indonesian Rupiah without decimals (e.g. 15.000)."""
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return '0'
    return f'{num:,}'.replace(',', '.')


@register.filter
def mul(value, arg):
    """Multiply two numeric values."""
    try:
        return int(round(float(value) * float(arg)))
    except (TypeError, ValueError):
        return 0
