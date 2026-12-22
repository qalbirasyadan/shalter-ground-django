"""Template context processors for navbar role flags and cart count."""
from .models import Cart


def shalter_context(request):
    user = getattr(request, 'user', None)
    if user and user.is_authenticated:
        is_admin = user.is_admin
        is_kasir = user.is_kasir
        is_customer = user.is_customer
        cart_count = sum(Cart.objects.filter(user=user).values_list('quantity', flat=True))
    else:
        is_admin = False
        is_kasir = False
        is_customer = True
        session_key = request.session.session_key
        if session_key:
            cart_count = sum(
                Cart.objects.filter(session_id=session_key, user__isnull=True).values_list('quantity', flat=True)
            )
        else:
            cart_count = 0

    return {
        'is_admin': is_admin,
        'is_kasir': is_kasir,
        'is_customer': is_customer,
        'cart_count': cart_count,
    }
