"""Order placement, customer/guest order history, and public order tracking."""
import random
from django.contrib import messages
from django.core.exceptions import PermissionDenied
from django.db import transaction
from django.shortcuts import get_object_or_404, redirect, render
from django.views.decorators.http import require_POST

from ..models import Cart, Order, OrderItem


VALID_ORDER_TYPES = {'pickup', 'dine-in', 'take_away', 'dine_in', 'delivery'}
VALID_PAYMENT_METHODS = {'cash', 'qris', 'transfer', 'bank_transfer'}


def order_list(request):
    tab = request.GET.get('tab', 'active')

    if request.user.is_authenticated:
        if request.user.is_admin:
            orders = Order.objects.select_related('user').order_by('-created_at')
            return render(request, 'admin/orders/index.html', {'orders': orders})
        qs = Order.objects.filter(user=request.user).order_by('-created_at')
    else:
        guest_order_ids = request.session.get('guest_order_ids', [])
        if not guest_order_ids:
            qs = Order.objects.none()
        else:
            qs = Order.objects.filter(id__in=guest_order_ids).order_by('-created_at')

    if tab == 'history':
        qs = qs.filter(status__in=['completed', 'cancelled'])
    else:
        qs = qs.filter(status__in=['pending', 'processing', 'paid'])

    return render(request, 'customer/orders/index.html', {'orders': qs, 'tab': tab})


@require_POST
def order_create(request):
    order_type = (request.POST.get('order_type') or '').strip()
    payment_method = (request.POST.get('payment_method') or '').strip()
    guest_name = (request.POST.get('guest_name') or '').strip()
    guest_phone = (request.POST.get('guest_phone') or '').strip() or None

    if order_type not in VALID_ORDER_TYPES:
        messages.error(request, 'Please select a valid order type.')
        return redirect('cart_index')

    if payment_method not in VALID_PAYMENT_METHODS:
        messages.error(request, 'Please select a valid payment method.')
        return redirect('cart_index')

    if not request.user.is_authenticated and not guest_name:
        messages.error(request, 'Please enter your name.')
        return redirect('cart_index')

    session_key = request.session.session_key
    if request.user.is_authenticated:
        cart_items = list(Cart.objects.select_related('product').filter(user=request.user))
    else:
        cart_items = list(Cart.objects.select_related('product').filter(session_id=session_key, user__isnull=True))

    if not cart_items:
        messages.error(request, 'Cart is empty.')
        return redirect('cart_index')

    total = sum(item.quantity * item.product.price for item in cart_items)
    otp = str(random.randint(100000, 999999))

    with transaction.atomic():
        order = Order.objects.create(
            user=request.user if request.user.is_authenticated else None,
            order_type=order_type,
            total_amount=total,
            payment_method=payment_method,
            status='pending',
            otp_code=otp,
            guest_name=guest_name if not request.user.is_authenticated else request.user.name,
            guest_phone=guest_phone,
        )

        for item in cart_items:
            OrderItem.objects.create(
                order=order,
                product=item.product,
                qty=item.quantity,
                price=item.product.price,
            )

        if request.user.is_authenticated:
            Cart.objects.filter(user=request.user).delete()
        else:
            Cart.objects.filter(session_id=session_key, user__isnull=True).delete()

    if request.user.is_authenticated:
        messages.success(request, 'Order placed successfully!')
        return redirect('orders_show', pk=order.pk)

    guest_orders = request.session.get('guest_order_ids', [])
    guest_orders.append(order.id)
    request.session['guest_order_ids'] = guest_orders
    request.session['order_placed'] = True
    request.session['placed_otp'] = otp
    request.session['placed_order_id'] = f'G-{order.id}'
    messages.success(request, f'Order placed! Your OTP is {otp}. Please save this ID: G-{order.id}')
    return redirect('cart_index')


def order_show(request, pk):
    order = get_object_or_404(
        Order.objects.select_related('user').prefetch_related('order_items__product'),
        pk=pk,
    )

    if request.user.is_authenticated:
        if request.user.is_admin:
            return render(request, 'admin/orders/show.html', {'order': order})
        if order.user_id != request.user.id:
            raise PermissionDenied('Unauthorized access to this order.')
    else:
        guest_orders = request.session.get('guest_order_ids', [])
        if order.id not in guest_orders:
            raise PermissionDenied('Unauthorized access or session expired.')

    return render(request, 'customer/orders/show.html', {'order': order})


def track_order(request):
    return render(request, 'track-order.html')


def track_order_search(request):
    code = (request.GET.get('order_code') or '').strip()
    clean_id = code.upper().replace('G-', '').replace('#', '').strip()

    if not clean_id.isdigit():
        messages.error(request, 'Invalid Order Code format.')
        return redirect('order_track')

    order = (
        Order.objects.prefetch_related('order_items__product')
        .filter(pk=int(clean_id))
        .first()
    )
    if not order:
        messages.error(request, 'Order not found.')
        return redirect('order_track')

    return render(request, 'track-order.html', {'order': order, 'order_code': code})
