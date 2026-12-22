"""Midtrans Snap/Core API helper (sandbox by default) with local simulation fallback."""
import hashlib
import hmac
from decimal import Decimal, InvalidOperation

import requests
from django.conf import settings
from django.utils import timezone

from .models import OrderItem


class MidtransError(Exception):
    """Raised when a Midtrans API request fails or returns an unexpected response."""


def midtrans_config():
    """Return active Midtrans configuration derived from Django settings."""
    server_key = getattr(settings, 'MIDTRANS_SERVER_KEY', '') or ''
    client_key = getattr(settings, 'MIDTRANS_CLIENT_KEY', '') or ''
    is_production = bool(getattr(settings, 'MIDTRANS_IS_PRODUCTION', False))
    has_keys = bool(server_key and client_key)

    if has_keys:
        base = 'https://api.midtrans.com' if is_production else 'https://api.sandbox.midtrans.com'
        snap = 'https://app.midtrans.com' if is_production else 'https://app.sandbox.midtrans.com'
        return {
            'mode': 'production' if is_production else 'sandbox',
            'simulation': False,
            'server_key': server_key,
            'client_key': client_key,
            'snap_url': f'{snap}/snap/v1/transactions',
            'snap_js_url': f'{snap}/snap/snap.js',
            'status_url': f'{base}/v2',
            'label': 'Midtrans Production' if is_production else 'Midtrans Sandbox',
        }

    return {
        'mode': 'simulation',
        'simulation': True,
        'server_key': '',
        'client_key': '',
        'snap_url': '',
        'snap_js_url': '',
        'status_url': '',
        'label': 'Midtrans Sandbox (Simulasi)',
    }


def midtrans_order_id(order) -> str:
    """Deterministic Midtrans order_id (max 50 chars) mapped back to a POS order."""
    return f'SHALTER-POS-{order.pk}'


def order_from_midtrans_id(midtrans_order_id: str):
    """Resolve a Midtrans order_id back to the local Order, or None."""
    prefix = 'SHALTER-POS-'
    if not midtrans_order_id or not midtrans_order_id.startswith(prefix):
        return None
    suffix = midtrans_order_id[len(prefix):]
    if not suffix.isdigit():
        return None
    from .models import Order
    return Order.all_objects.filter(pk=int(suffix)).first()


def _enabled_payments(payment_method: str):
    if payment_method == 'transfer':
        return ['bank_transfer']
    return ['qris', 'gopay', 'shopeepay']


def create_snap_transaction(order, payment_method: str) -> dict:
    """Create a Snap transaction for a pending POS order and return its token."""
    cfg = midtrans_config()
    if cfg['simulation']:
        return {
            'mode': 'simulation',
            'midtrans_order_id': midtrans_order_id(order),
            'snap_token': None,
        }

    item_details = [
        {
            'id': str(item.product_id),
            'name': (item.product.name if item.product else 'Produk')[:50],
            'price': int(item.price),
            'quantity': int(item.qty),
        }
        for item in OrderItem.objects.filter(order=order).select_related('product')
    ]
    if not item_details:
        raise MidtransError('Item transaksi tidak ditemukan untuk Midtrans.')

    # Midtrans requires sum(item.price * qty) == gross_amount exactly.
    # Represent promo discounts as a negative-price discount item.
    items_subtotal = sum(item['price'] * item['quantity'] for item in item_details)
    discount = items_subtotal - int(order.total_amount)
    if discount > 0:
        item_details.append(
            {
                'id': 'DISCOUNT',
                'name': 'Diskon Promo',
                'price': -discount,
                'quantity': 1,
            }
        )

    payload = {
        'transaction_details': {
            'order_id': midtrans_order_id(order),
            'gross_amount': int(order.total_amount),
        },
        'item_details': item_details,
        'customer_details': {
            'first_name': (order.guest_name or 'Walk-in')[:50],
        },
        'enabled_payments': _enabled_payments(payment_method),
    }

    try:
        response = requests.post(
            cfg['snap_url'],
            json=payload,
            auth=(cfg['server_key'], ''),
            timeout=15,
        )
    except requests.RequestException as exc:
        raise MidtransError(f'Gagal menghubungi Midtrans: {exc}') from exc

    if response.status_code != 201:
        detail = ''
        try:
            body = response.json()
            detail = body.get('error_messages') or body.get('message') or ''
        except ValueError:
            detail = response.text[:200]
        raise MidtransError(f'Midtrans menolak transaksi ({response.status_code}): {detail}')

    token = response.json().get('token')
    if not token:
        raise MidtransError('Midtrans tidak mengembalikan Snap token.')
    return {
        'mode': cfg['mode'],
        'midtrans_order_id': midtrans_order_id(order),
        'snap_token': token,
    }


def get_transaction_status(midtrans_id: str) -> dict:
    """Fetch transaction status from Midtrans Core API."""
    cfg = midtrans_config()
    if cfg['simulation']:
        raise MidtransError('Mode simulasi tidak memakai Core API Midtrans.')
    try:
        response = requests.get(
            f"{cfg['status_url']}/{midtrans_id}/status",
            auth=(cfg['server_key'], ''),
            timeout=15,
        )
    except requests.RequestException as exc:
        raise MidtransError(f'Gagal mengecek status Midtrans: {exc}') from exc
    if response.status_code != 200:
        raise MidtransError(f'Gagal mengecek status Midtrans ({response.status_code}).')
    return response.json()


def verify_notification_signature(payload: dict) -> bool:
    """Verify Midtrans webhook signature_key (SHA512)."""
    cfg = midtrans_config()
    if cfg['simulation'] or not cfg['server_key']:
        return False
    order_id = str(payload.get('order_id') or '')
    status_code = str(payload.get('status_code') or '')
    gross_amount = str(payload.get('gross_amount') or '')
    signature = str(payload.get('signature_key') or '')
    expected = hashlib.sha512(
        f'{order_id}{status_code}{gross_amount}{cfg["server_key"]}'.encode('utf-8')
    ).hexdigest()
    return bool(signature) and hmac.compare_digest(expected, signature)


def amount_matches(expected_amount, actual_amount) -> bool:
    """Compare amounts safely; Midtrans sends strings like '28000' or '28000.00'."""
    try:
        return Decimal(str(expected_amount)) == Decimal(str(actual_amount))
    except (InvalidOperation, TypeError, ValueError):
        return False


def restore_order_stock(order):
    """Return stock of a cancelled/unpaid order's items."""
    for item in OrderItem.objects.filter(order=order).select_related('product'):
        product = item.product
        if not product:
            continue
        product.stock += item.qty
        product.availability = 'in stock'
        product.save(update_fields=['stock', 'availability', 'updated_at'])


def apply_midtrans_status(order, status_data: dict, actor=None):
    """Apply a Midtrans transaction status payload to the POS order; return status label."""
    tx_status = str(status_data.get('transaction_status') or '').lower()
    fraud_status = str(status_data.get('fraud_status') or '').lower()
    now = timezone.now()

    if tx_status in ('settlement', 'capture') and fraud_status in ('accept', ''):
        if order.status != 'completed':
            order.status = 'completed'
            order.confirmed_at = now
            order.confirmed_by = actor
            order.save(update_fields=['status', 'confirmed_at', 'confirmed_by', 'updated_at'])
        return 'completed'

    if tx_status in ('expire', 'cancel', 'deny'):
        if order.status in ('pending', 'processing'):
            order.status = 'cancelled'
            order.save(update_fields=['status', 'updated_at'])
            restore_order_stock(order)
        return 'cancelled'

    if tx_status == 'pending' and order.status != 'pending':
        order.status = 'pending'
        order.save(update_fields=['status', 'updated_at'])
    return order.status
