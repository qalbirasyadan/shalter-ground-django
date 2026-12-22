"""Shopping cart views supporting both authenticated users and guest sessions."""
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..models import Cart, Order, Product


def _ensure_session_key(request) -> str:
    if not request.session.session_key:
        request.session.create()
    return request.session.session_key


def _owns_cart_item(request, cart_item: Cart) -> bool:
    if request.user.is_authenticated:
        return cart_item.user_id == request.user.id
    return cart_item.user_id is None and cart_item.session_id == request.session.session_key


def cart_index(request):
    session_key = _ensure_session_key(request)

    if request.user.is_authenticated:
        cart_items = Cart.objects.select_related('product').filter(user=request.user)
        recent_orders = Order.objects.filter(user=request.user).order_by('-created_at')[:5]
    else:
        cart_items = Cart.objects.select_related('product').filter(session_id=session_key, user__isnull=True)
        guest_order_ids = request.session.get('guest_order_ids', [])
        recent_orders = Order.objects.filter(id__in=guest_order_ids).order_by('-created_at')[:5]

    subtotal = sum(item.product.price * item.quantity for item in cart_items)
    tax = int(round(subtotal * 0.1))
    grand_total = subtotal + tax

    order_placed = request.session.pop('order_placed', False)
    placed_otp = request.session.pop('placed_otp', None)
    placed_order_id = request.session.pop('placed_order_id', None)

    return render(
        request,
        'cart/index.html',
        {
            'cart_items': cart_items,
            'recent_orders': recent_orders,
            'subtotal': subtotal,
            'tax': tax,
            'grand_total': grand_total,
            'order_placed': order_placed,
            'placed_otp': placed_otp,
            'placed_order_id': placed_order_id,
        },
    )


@require_POST
def cart_add(request):
    product_id = request.POST.get('product_id')
    product = get_object_or_404(Product, pk=product_id)

    raw_qty = request.POST.get('quantity') or request.POST.get('qty') or '1'
    try:
        qty = max(1, int(raw_qty))
    except ValueError:
        qty = 1

    session_key = _ensure_session_key(request)

    if request.user.is_authenticated:
        cart_item = Cart.objects.filter(user=request.user, product=product).first()
    else:
        cart_item = Cart.objects.filter(session_id=session_key, user__isnull=True, product=product).first()

    if cart_item:
        cart_item.quantity += qty
        cart_item.save(update_fields=['quantity', 'updated_at'])
    else:
        Cart.objects.create(
            user=request.user if request.user.is_authenticated else None,
            session_id=None if request.user.is_authenticated else session_key,
            product=product,
            quantity=qty,
        )

    messages.success(request, 'Item added to cart!')
    if request.POST.get('action') == 'checkout':
        return redirect('cart_index')

    return redirect(request.META.get('HTTP_REFERER') or 'menu')


@require_POST
def cart_update(request, pk):
    cart_item = get_object_or_404(Cart, pk=pk)
    if not _owns_cart_item(request, cart_item):
        raise PermissionDenied('Unauthorized')

    try:
        qty = int(request.POST.get('quantity', '1'))
    except ValueError:
        qty = 1

    if qty < 1:
        qty = 1

    cart_item.quantity = qty
    cart_item.save(update_fields=['quantity', 'updated_at'])
    messages.success(request, 'Cart updated!')
    return redirect('cart_index')


@require_POST
def cart_remove(request, pk):
    cart_item = get_object_or_404(Cart, pk=pk)
    if not _owns_cart_item(request, cart_item):
        raise PermissionDenied('Unauthorized')

    cart_item.delete()
    messages.success(request, 'Item removed from cart.')
    return redirect('cart_index')
