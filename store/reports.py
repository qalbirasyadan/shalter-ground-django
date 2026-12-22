"""Monthly sales report data and Excel (.xlsx) export for Shalter Ground."""
import calendar
import io
import json
from datetime import date, datetime, time as dt_time

from django.db.models import Sum
from django.utils import timezone
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from .models import Order, OrderItem

MONTH_LABELS = ['Jan', 'Feb', 'Mar', 'Apr', 'Mei', 'Jun', 'Jul', 'Agu', 'Sep', 'Okt', 'Nov', 'Des']
MONTH_FULL_LABELS = [
    'Januari', 'Februari', 'Maret', 'April', 'Mei', 'Juni',
    'Juli', 'Agustus', 'September', 'Oktober', 'November', 'Desember',
]

CURRENCY_FORMAT = '"Rp "#,##0'
THIN_BORDER = Border(
    left=Side(style='thin', color='D4D4D4'),
    right=Side(style='thin', color='D4D4D4'),
    top=Side(style='thin', color='D4D4D4'),
    bottom=Side(style='thin', color='D4D4D4'),
)
TITLE_FILL = PatternFill('solid', fgColor='141414')
TITLE_FONT = Font(bold=True, size=14, color='FF5E00')
SECTION_FONT = Font(bold=True, size=11, color='141414')
HEADER_FILL = PatternFill('solid', fgColor='FF5E00')
HEADER_FONT = Font(bold=True, color='000000')
TOTAL_FILL = PatternFill('solid', fgColor='FFF0E6')
TOTAL_FONT = Font(bold=True, color='141414')


def _month_date_bounds(year: int, month: int):
    """Return first and last calendar dates of a given month."""
    return date(year, month, 1), date(year, month, calendar.monthrange(year, month)[1])


def _month_bounds(year: int, month: int):
    """Return timezone-aware first and last instants of a given month."""
    start_date, end_date = _month_date_bounds(year, month)
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start_date, dt_time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(end_date, dt_time.max), tz)
    return start_dt, end_dt


def _build_monthly_sales(year: int):
    """Aggregate completed orders per month plus yearly KPIs and top products."""
    tz = timezone.get_current_timezone()
    year_start = timezone.make_aware(datetime(year, 1, 1, 0, 0, 0), tz)
    year_end = timezone.make_aware(datetime(year, 12, 31, 23, 59, 59, 999999), tz)

    year_orders_qs = Order.objects.filter(created_at__range=(year_start, year_end), status='completed')

    revenue_by_month = [0] * 12
    count_by_month = [0] * 12
    for created_at, amount in year_orders_qs.values_list('created_at', 'total_amount'):
        m_idx = timezone.localtime(created_at).month - 1
        revenue_by_month[m_idx] += amount
        count_by_month[m_idx] += 1

    monthly_breakdown = [
        {
            'month_num': i + 1,
            'label': MONTH_LABELS[i],
            'revenue': revenue_by_month[i],
            'orders_count': count_by_month[i],
        }
        for i in range(12)
    ]
    year_revenue = sum(revenue_by_month)
    year_orders_count = sum(count_by_month)
    active_months = sum(1 for r in revenue_by_month if r > 0)
    avg_monthly_revenue = round(year_revenue / active_months) if active_months else 0

    best_idx = max(range(12), key=lambda i: revenue_by_month[i])
    best_month = monthly_breakdown[best_idx] if revenue_by_month[best_idx] > 0 else None

    top_products = list(
        OrderItem.objects.filter(order__in=year_orders_qs)
        .values('product__name')
        .annotate(total_qty=Sum('qty'))
        .order_by('-total_qty')[:5]
    )

    return {
        'monthly_breakdown': monthly_breakdown,
        'monthly_labels_json': json.dumps(MONTH_LABELS),
        'monthly_revenue_json': json.dumps(revenue_by_month),
        'monthly_orders_json': json.dumps(count_by_month),
        'year_revenue': year_revenue,
        'year_orders_count': year_orders_count,
        'avg_monthly_revenue': avg_monthly_revenue,
        'best_month': best_month,
        'top_products': top_products,
    }


def _style_title(ws, cell_range, text):
    start, end = cell_range.split(':')
    for row in ws[start:end]:
        for cell in row:
            cell.fill = TITLE_FILL
    ws.merge_cells(cell_range)
    cell = ws[start]
    cell.value = text
    cell.font = TITLE_FONT
    cell.alignment = Alignment(vertical='center', horizontal='left', indent=1)
    ws.row_dimensions[cell.row].height = 30


def _style_header_row(ws, row_idx, headers):
    for col_idx, title in enumerate(headers, start=1):
        cell = ws.cell(row=row_idx, column=col_idx, value=title)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = THIN_BORDER
        cell.alignment = Alignment(horizontal='center', vertical='center')
    ws.row_dimensions[row_idx].height = 24


def _set_column_widths(ws, widths):
    for col_idx, width in enumerate(widths, start=1):
        ws.column_dimensions[get_column_letter(col_idx)].width = width


def build_monthly_excel(year: int, month: int, start_date: date, end_date: date) -> bytes:
    """Build a styled .xlsx workbook for a specific month and return its bytes."""
    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start_date, dt_time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(end_date, dt_time.max), tz)

    orders = list(
        Order.objects.select_related('user', 'confirmed_by')
        .filter(created_at__range=(start_dt, end_dt), status='completed')
        .order_by('created_at')
    )
    total_revenue = sum(order.total_amount for order in orders)
    total_orders = len(orders)
    avg_transaction = round(total_revenue / total_orders) if total_orders else 0

    period_label = f'{MONTH_FULL_LABELS[month - 1]} {year}'
    printed_at = timezone.localtime(timezone.now()).strftime('%d/%m/%Y %H:%M WIB')
    yearly = _build_monthly_sales(year)

    product_stats = {}
    for item in OrderItem.objects.filter(order_id__in=[o.id for o in orders]).values('product__name', 'qty', 'price'):
        name = item['product__name'] or 'Produk'
        entry = product_stats.setdefault(name, {'qty': 0, 'revenue': 0})
        entry['qty'] += item['qty']
        entry['revenue'] += item['qty'] * item['price']
    top_products = sorted(product_stats.items(), key=lambda pair: (-pair[1]['qty'], pair[0]))

    wb = Workbook()

    # Sheet 1: Ringkasan + Rekap Bulanan
    ws = wb.active
    ws.title = 'Ringkasan Bulanan'
    _style_title(ws, 'A1:C1', 'SHALTER GROUND — LAPORAN PENJUALAN BULANAN')
    ws['A2'] = f'Periode: {period_label}'
    ws['A2'].font = Font(bold=True, size=11)
    ws['A3'] = f'Dicetak: {printed_at}'

    ws['A5'] = 'RINGKASAN PERIODE'
    ws['A5'].font = SECTION_FONT
    summary_rows = [
        ('Total Omzet', total_revenue, CURRENCY_FORMAT),
        ('Total Transaksi Selesai', total_orders, '#,##0'),
        ('Rata-rata per Transaksi', avg_transaction, CURRENCY_FORMAT),
    ]
    for idx, (label, value, number_format) in enumerate(summary_rows, start=6):
        ws.cell(row=idx, column=1, value=label).font = Font(bold=True)
        value_cell = ws.cell(row=idx, column=2, value=value)
        value_cell.number_format = number_format
        value_cell.alignment = Alignment(horizontal='right')
        value_cell.font = Font(bold=True, color='FF5E00')
        for col in (1, 2):
            ws.cell(row=idx, column=col).border = THIN_BORDER

    rekap_title_row = 10
    ws.cell(row=rekap_title_row, column=1, value=f'REKAP PENJUALAN PER BULAN TAHUN {year}').font = SECTION_FONT
    rekap_header_row = rekap_title_row + 1
    _style_header_row(ws, rekap_header_row, ['Bulan', 'Jumlah Transaksi', 'Total Omzet'])
    for idx, row in enumerate(yearly['monthly_breakdown'], start=rekap_header_row + 1):
        ws.cell(row=idx, column=1, value=MONTH_FULL_LABELS[row['month_num'] - 1])
        ws.cell(row=idx, column=2, value=row['orders_count']).number_format = '#,##0'
        ws.cell(row=idx, column=3, value=row['revenue']).number_format = CURRENCY_FORMAT
        for col in range(1, 4):
            cell = ws.cell(row=idx, column=col)
            cell.border = THIN_BORDER
            if col > 1:
                cell.alignment = Alignment(horizontal='right')
            if month == row['month_num']:
                cell.fill = TOTAL_FILL
                cell.font = TOTAL_FONT

    total_row = rekap_header_row + 13
    ws.cell(row=total_row, column=1, value='TOTAL TAHUNAN')
    ws.cell(row=total_row, column=2, value=yearly['year_orders_count']).number_format = '#,##0'
    ws.cell(row=total_row, column=3, value=yearly['year_revenue']).number_format = CURRENCY_FORMAT
    for col in range(1, 4):
        cell = ws.cell(row=total_row, column=col)
        cell.fill = TOTAL_FILL
        cell.font = TOTAL_FONT
        cell.border = THIN_BORDER
        if col > 1:
            cell.alignment = Alignment(horizontal='right')
    _set_column_widths(ws, [28, 22, 22])

    # Sheet 2: Detail Transaksi
    ws_detail = wb.create_sheet('Detail Transaksi')
    _style_title(ws_detail, 'A1:H1', f'DETAIL TRANSAKSI — {period_label}')
    ws_detail['A2'] = f'Periode: {start_date.strftime("%d/%m/%Y")} - {end_date.strftime("%d/%m/%Y")} | {total_orders} transaksi selesai'
    headers = ['Tanggal', 'No. Nota', 'Pelanggan', 'Tipe Order', 'Metode Pembayaran', 'Kasir', 'Status', 'Total (Rp)']
    _style_header_row(ws_detail, 4, headers)
    for row_idx, order in enumerate(orders, start=5):
        values = [
            timezone.localtime(order.created_at).strftime('%d/%m/%Y %H:%M'),
            f'#POS-{order.id}',
            order.guest_name or (order.user.name if order.user else 'Walk-in'),
            order.get_order_type_display(),
            order.get_payment_method_display(),
            order.confirmed_by.name if order.confirmed_by else '-',
            order.get_status_display(),
            order.total_amount,
        ]
        for col_idx, value in enumerate(values, start=1):
            cell = ws_detail.cell(row=row_idx, column=col_idx, value=value)
            cell.border = THIN_BORDER
            if col_idx == 8:
                cell.number_format = CURRENCY_FORMAT
                cell.alignment = Alignment(horizontal='right')
    detail_total_row = 5 + total_orders
    ws_detail.cell(row=detail_total_row, column=1, value='TOTAL PERIODE')
    ws_detail.merge_cells(start_row=detail_total_row, start_column=1, end_row=detail_total_row, end_column=7)
    total_cell = ws_detail.cell(row=detail_total_row, column=8, value=total_revenue)
    total_cell.number_format = CURRENCY_FORMAT
    total_cell.alignment = Alignment(horizontal='right')
    for col in range(1, 9):
        cell = ws_detail.cell(row=detail_total_row, column=col)
        cell.fill = TOTAL_FILL
        cell.font = TOTAL_FONT
        cell.border = THIN_BORDER
    ws_detail.freeze_panes = 'A5'
    ws_detail.auto_filter.ref = f'A4:H{max(detail_total_row - 1, 4)}'
    _set_column_widths(ws_detail, [19, 14, 26, 16, 24, 22, 14, 18])

    # Sheet 3: Produk Terlaris
    ws_products = wb.create_sheet('Produk Terlaris')
    _style_title(ws_products, 'A1:C1', f'PRODUK TERLARIS — {period_label}')
    _style_header_row(ws_products, 3, ['Produk', 'Qty Terjual', 'Total Pendapatan'])
    for row_idx, (name, stats) in enumerate(top_products, start=4):
        ws_products.cell(row=row_idx, column=1, value=name)
        ws_products.cell(row=row_idx, column=2, value=stats['qty']).number_format = '#,##0'
        ws_products.cell(row=row_idx, column=3, value=stats['revenue']).number_format = CURRENCY_FORMAT
        for col in range(1, 4):
            cell = ws_products.cell(row=row_idx, column=col)
            cell.border = THIN_BORDER
            if col > 1:
                cell.alignment = Alignment(horizontal='right')
    if not top_products:
        ws_products.cell(row=4, column=1, value='Belum ada penjualan produk di periode ini.')
    product_total_row = 4 + len(top_products)
    ws_products.cell(row=product_total_row, column=1, value='TOTAL')
    ws_products.cell(row=product_total_row, column=2, value=sum(s['qty'] for _, s in top_products)).number_format = '#,##0'
    ws_products.cell(row=product_total_row, column=3, value=sum(s['revenue'] for _, s in top_products)).number_format = CURRENCY_FORMAT
    for col in range(1, 4):
        cell = ws_products.cell(row=product_total_row, column=col)
        cell.fill = TOTAL_FILL
        cell.font = TOTAL_FONT
        cell.border = THIN_BORDER
        if col > 1:
            cell.alignment = Alignment(horizontal='right')
    ws_products.freeze_panes = 'A4'
    _set_column_widths(ws_products, [36, 16, 24])

    output = io.BytesIO()
    wb.save(output)
    return output.getvalue()
