"""Kasir (cashier) POS views: live POS terminal, checkout with stock deduction, receipt, and order history."""
import json
from datetime import datetime, time as dt_time

from django.contrib import messages
from django.db import transaction
from django.db.models import Sum
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.utils import timezone
from django.views.decorators.csrf import csrf_exempt
from django.views.decorators.http import require_POST

from ..decorators import kasir_required
from ..midtrans import (
    MidtransError,
    amount_matches,
    apply_midtrans_status,
    create_snap_transaction,
    get_transaction_status,
    midtrans_config,
    midtrans_order_id,
    order_from_midtrans_id,
    restore_order_stock,
    verify_notification_signature,
)
from ..models import Category, Order, OrderItem, Product, Promo


VALID_STATUSES = {'pending', 'processing', 'completed', 'cancelled'}
VALID_ORDER_TYPES = {'dine-in', 'take_away'}
VALID_PAYMENT_METHODS = {'cash', 'qris', 'transfer'}


@kasir_required
def kasir_pos(request):
    categories = Category.objects.all().order_by('name')
    products = Product.objects.select_related('category').order_by('category__name', 'name')
    products_data = [
        {
            'id': p.id,
            'name': p.name,
            'price': p.price,
            'stock': p.stock,
            'category_id': p.category_id,
            'category_name': p.category.name if p.category else 'Menu',
            'image_url': p.image_url,
        }
        for p in products
    ]
    cfg = midtrans_config()
    return render(
        request,
        'kasir/pos.html',
        {
            'categories': categories,
            'products': products,
            'products_json': json.dumps(products_data),
            'midtrans_mode': cfg['mode'],
            'midtrans_mode_label': cfg['label'],
            'midtrans_client_key': cfg['client_key'],
            'midtrans_snap_js_url': cfg['snap_js_url'],
        },
    )


@kasir_required
def kasir_check_promo(request):
    code = (request.GET.get('code') or '').strip().upper()
    if not code:
        return JsonResponse({'valid': False, 'message': 'Masukkan kode promo.'}, status=400)

    today = timezone.localdate()
    promo = Promo.objects.filter(code__iexact=code).first()
    if not promo:
        return JsonResponse({'valid': False, 'message': 'Kode promo tidak ditemukan.'}, status=404)
    if promo.valid_until < today:
        return JsonResponse({'valid': False, 'message': 'Kode promo sudah kedaluwarsa.'}, status=400)

    return JsonResponse(
        {
            'valid': True,
            'code': promo.code,
            'discount_percentage': promo.discount_percentage,
            'description': promo.description,
        }
    )


@kasir_required
@require_POST
def kasir_pos_checkout(request):
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'message': 'Format data transaksi tidak valid.'}, status=400)

    items = payload.get('items') or []
    order_type = (payload.get('order_type') or 'dine-in').strip()
    payment_method = (payload.get('payment_method') or 'cash').strip()
    customer_name = (payload.get('customer_name') or '').strip() or 'Walk-in'
    promo_code = (payload.get('promo_code') or '').strip().upper()
    raw_cash = payload.get('cash_received')

    if not items:
        return JsonResponse({'ok': False, 'message': 'Keranjang kasir masih kosong.'}, status=400)
    if order_type not in VALID_ORDER_TYPES:
        order_type = 'dine-in'
    if payment_method not in VALID_PAYMENT_METHODS:
        return JsonResponse({'ok': False, 'message': 'Metode pembayaran tidak valid.'}, status=400)

    try:
        with transaction.atomic():
            subtotal = 0
            resolved_items = []
            for entry in items:
                product_id = entry.get('id')
                qty = int(entry.get('qty') or 0)
                if qty <= 0:
                    continue
                product = Product.objects.select_for_update().filter(pk=product_id).first()
                if not product:
                    raise ValueError('Salah satu produk tidak ditemukan.')
                if product.stock < qty:
                    raise ValueError(f'Stok "{product.name}" tidak mencukupi (tersisa {product.stock}).')
                subtotal += product.price * qty
                resolved_items.append((product, qty))

            if not resolved_items:
                raise ValueError('Tidak ada item valid untuk diproses.')

            discount_amount = 0
            applied_promo_code = ''
            discount_pct = 0
            if promo_code:
                promo = Promo.objects.filter(code__iexact=promo_code).first()
                if not promo:
                    raise ValueError('Kode promo tidak ditemukan.')
                if promo.valid_until < timezone.localdate():
                    raise ValueError('Kode promo sudah kedaluwarsa.')
                discount_pct = max(0, min(100, int(promo.discount_percentage)))
                discount_amount = round(subtotal * discount_pct / 100)
                applied_promo_code = promo.code

            total_amount = max(0, subtotal - discount_amount)

            cash_received = None
            change_amount = 0
            if payment_method == 'cash':
                try:
                    cash_received = int(raw_cash) if raw_cash not in (None, '') else total_amount
                except (TypeError, ValueError):
                    raise ValueError('Nominal uang diterima tidak valid.')
                if cash_received < total_amount:
                    raise ValueError('Uang diterima kurang dari total pembayaran.')
                change_amount = cash_received - total_amount

            now = timezone.now()
            use_midtrans = payment_method in ('qris', 'transfer')
            order = Order.objects.create(
                user=None,
                order_type=order_type,
                guest_name=customer_name,
                total_amount=total_amount,
                payment_method=payment_method,
                status='pending' if use_midtrans else 'completed',
                confirmed_at=None if use_midtrans else now,
                confirmed_by=None if use_midtrans else request.user,
            )

            for product, qty in resolved_items:
                OrderItem.objects.create(
                    order=order,
                    product=product,
                    qty=qty,
                    price=product.price,
                )
                product.stock -= qty
                if product.stock <= 0:
                    product.stock = 0
                    product.availability = 'out of stock'
                product.save(update_fields=['stock', 'availability', 'updated_at'])

    except ValueError as exc:
        return JsonResponse({'ok': False, 'message': str(exc)}, status=400)

    receipt_meta = request.session.get('pos_receipt_meta', {})
    receipt_meta[str(order.id)] = {
        'subtotal': subtotal,
        'promo_code': applied_promo_code,
        'discount_pct': discount_pct,
        'discount_amount': discount_amount,
        'cash_received': cash_received,
        'change_amount': change_amount,
    }
    request.session['pos_receipt_meta'] = receipt_meta
    request.session.modified = True

    if payment_method in ('qris', 'transfer'):
        cfg = midtrans_config()
        try:
            tx = create_snap_transaction(order, payment_method)
        except MidtransError as exc:
            order.status = 'cancelled'
            order.save(update_fields=['status', 'updated_at'])
            restore_order_stock(order)
            return JsonResponse({'ok': False, 'message': str(exc)}, status=502)

        is_simulation = tx['mode'] == 'simulation'
        return JsonResponse(
            {
                'ok': True,
                'order_id': order.id,
                'payment_flow': tx['mode'],
                'midtrans_order_id': tx['midtrans_order_id'],
                'snap_token': tx['snap_token'],
                'client_key': cfg['client_key'],
                'confirm_url': reverse(
                    'kasir_midtrans_simulate' if is_simulation else 'kasir_midtrans_confirm',
                    kwargs={'pk': order.pk},
                ),
                'redirect_url': reverse('kasir_receipt', kwargs={'pk': order.pk}),
                'total_amount': order.total_amount,
            }
        )

    return JsonResponse(
        {
            'ok': True,
            'order_id': order.id,
            'payment_flow': 'instant',
            'redirect_url': reverse('kasir_receipt', kwargs={'pk': order.pk}),
        }
    )


@kasir_required
@require_POST
def kasir_midtrans_confirm(request, pk):
    """Verify a Midtrans transaction via Core API and finalize the POS order."""
    cfg = midtrans_config()
    if cfg['simulation']:
        return JsonResponse({'ok': False, 'message': 'Mode simulasi aktif; gunakan endpoint simulasi.'}, status=403)

    order = get_object_or_404(Order, pk=pk)
    try:
        status_data = get_transaction_status(midtrans_order_id(order))
    except MidtransError as exc:
        return JsonResponse({'ok': False, 'message': str(exc)}, status=502)

    if not amount_matches(order.total_amount, status_data.get('gross_amount')):
        return JsonResponse({'ok': False, 'message': 'Nominal transaksi Midtrans tidak cocok.'}, status=400)

    new_status = apply_midtrans_status(order, status_data, actor=request.user)
    return JsonResponse(
        {
            'ok': new_status == 'completed',
            'status': new_status,
            'message': 'Pembayaran belum selesai.' if new_status == 'pending' else '',
            'redirect_url': reverse('kasir_receipt', kwargs={'pk': order.pk}),
        }
    )


@kasir_required
@require_POST
def kasir_midtrans_simulate(request, pk):
    """Simulate a Midtrans settlement/cancel locally when no keys are configured."""
    cfg = midtrans_config()
    if not cfg['simulation']:
        return JsonResponse({'ok': False, 'message': 'Mode simulasi tidak aktif.'}, status=403)

    order = get_object_or_404(Order, pk=pk)
    try:
        body = json.loads(request.body.decode('utf-8')) if request.body else {}
    except (json.JSONDecodeError, UnicodeDecodeError):
        body = {}
    action = str(body.get('action') or request.POST.get('action') or 'paid').strip()

    if action == 'paid':
        status_data = {'transaction_status': 'settlement', 'fraud_status': 'accept'}
    elif action == 'cancel':
        status_data = {'transaction_status': 'cancel'}
    else:
        return JsonResponse({'ok': False, 'message': 'Aksi simulasi tidak valid.'}, status=400)

    new_status = apply_midtrans_status(order, status_data, actor=request.user)
    return JsonResponse(
        {
            'ok': new_status == 'completed',
            'status': new_status,
            'redirect_url': reverse('kasir_receipt', kwargs={'pk': order.pk}),
        }
    )


@csrf_exempt
@require_POST
def midtrans_notification(request):
    """Webhook endpoint for Midtrans payment status notifications."""
    try:
        payload = json.loads(request.body.decode('utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError):
        return JsonResponse({'ok': False, 'message': 'Invalid JSON.'}, status=400)

    if not verify_notification_signature(payload):
        return JsonResponse({'ok': False, 'message': 'Invalid signature_key.'}, status=403)

    order = order_from_midtrans_id(str(payload.get('order_id') or ''))
    if not order:
        return JsonResponse({'ok': False, 'message': 'Order not found.'}, status=404)

    if not amount_matches(order.total_amount, payload.get('gross_amount')):
        return JsonResponse({'ok': False, 'message': 'Amount mismatch.'}, status=400)

    apply_midtrans_status(order, payload)
    return JsonResponse({'ok': True})


@kasir_required
def kasir_receipt(request, pk):
    order = get_object_or_404(
        Order.objects.select_related('confirmed_by').prefetch_related('order_items__product'),
        pk=pk,
    )
    items = list(order.order_items.all())
    computed_subtotal = sum(item.price * item.qty for item in items)
    meta = (request.session.get('pos_receipt_meta') or {}).get(str(order.id), {})

    return render(
        request,
        'kasir/receipt.html',
        {
            'order': order,
            'items': items,
            'subtotal': meta.get('subtotal', computed_subtotal),
            'promo_code': meta.get('promo_code', ''),
            'discount_pct': meta.get('discount_pct', 0),
            'discount_amount': meta.get('discount_amount', max(0, computed_subtotal - order.total_amount)),
            'cash_received': meta.get('cash_received'),
            'change_amount': meta.get('change_amount', 0),
            'midtrans_order_id': (
                midtrans_order_id(order)
                if order.payment_method in ('qris', 'transfer')
                else ''
            ),
        },
    )


@kasir_required
def kasir_dashboard(request):
    today = timezone.localdate()
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(today, dt_time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(today, dt_time.max), tz)

    today_orders = Order.objects.filter(created_at__range=(start_dt, end_dt), status='completed')
    today_revenue = today_orders.aggregate(total=Sum('total_amount'))['total'] or 0
    today_count = today_orders.count()
    today_items = (
        OrderItem.objects.filter(order__in=today_orders).aggregate(qty=Sum('qty'))['qty'] or 0
    )

    recent_orders = (
        Order.objects.select_related('confirmed_by')
        .order_by('-created_at')[:10]
    )
    return render(
        request,
        'kasir/dashboard.html',
        {
            'today_revenue': today_revenue,
            'today_count': today_count,
            'today_items': today_items,
            'recent_orders': recent_orders,
            'today': today,
        },
    )


@kasir_required
def kasir_orders_index(request):
    tab = request.GET.get('tab', 'history')
    qs = Order.objects.select_related('user', 'confirmed_by').order_by('-created_at')
    if tab == 'active':
        qs = qs.filter(status__in=['pending', 'processing'])
    else:
        qs = qs.filter(status__in=['completed', 'cancelled'])
    return render(request, 'kasir/orders/index.html', {'orders': qs, 'tab': tab})


@kasir_required
def kasir_orders_show(request, pk):
    order = get_object_or_404(
        Order.objects.select_related('user', 'confirmed_by').prefetch_related('order_items__product'),
        pk=pk,
    )
    return render(request, 'kasir/orders/show.html', {'order': order})


@kasir_required
@require_POST
def kasir_order_update(request, pk):
    order = get_object_or_404(Order, pk=pk)
    status = (request.POST.get('status') or '').strip()
    if status not in VALID_STATUSES:
        messages.error(request, 'Status tidak valid.')
        return redirect('kasir_orders_show', pk=order.pk)

    previous_status = order.status
    order.status = status
    if status == 'cancelled' and previous_status in ('pending', 'processing'):
        restore_order_stock(order)
    if status == 'completed' and not order.confirmed_at:
        order.confirmed_at = timezone.now()
        order.confirmed_by = request.user
    order.save()

    messages.success(request, 'Status transaksi berhasil diperbarui.')
    target_tab = 'history' if status in ('completed', 'cancelled') else 'active'
    return redirect(f"{reverse('kasir_orders_index')}?tab={target_tab}")
