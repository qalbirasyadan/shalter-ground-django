"""Admin panel CRUD views and sales reports."""
import time
from datetime import datetime, time as dt_time
from django.contrib import messages
from django.core.paginator import Paginator
from django.db.models import Sum
from django.http import HttpResponse
from django.shortcuts import get_object_or_404, redirect, render
from django.utils import timezone
from django.utils.text import slugify
from django.views.decorators.http import require_POST

from ..decorators import admin_required
from ..forms import CareerForm, CategoryForm, MenuForm, NewsForm, PageForm, ProductForm, PromoForm
from ..models import Career, Category, Menu, News, Order, Page, Product, Promo, User
from ..reports import (
    MONTH_FULL_LABELS,
    MONTH_LABELS,
    _build_monthly_sales,
    _month_bounds,
    _month_date_bounds,
    build_monthly_excel,
)


@admin_required
def admin_dashboard(request):
    now = timezone.localtime(timezone.now())
    current_year = now.year
    monthly = _build_monthly_sales(current_year)
    current_month_data = monthly['monthly_breakdown'][now.month - 1]
    total_products = Product.objects.count()
    total_staff = User.objects.filter(role__in=['admin', 'super_admin', 'kasir']).count()

    return render(
        request,
        'admin/dashboard.html',
        {
            'current_year': current_year,
            'current_month': now.month,
            'current_month_label': current_month_data['label'],
            'month_revenue': current_month_data['revenue'],
            'month_orders': current_month_data['orders_count'],
            'total_products': total_products,
            'total_staff': total_staff,
            **monthly,
        },
    )


# --- Products ---
@admin_required
def admin_products_index(request):
    qs = Product.objects.select_related('category').order_by('-created_at')
    category_id = request.GET.get('category_id') or ''
    if category_id.isdigit():
        qs = qs.filter(category_id=int(category_id))
    categories = Category.objects.all().order_by('name')
    return render(
        request,
        'admin/products/index.html',
        {
            'products': qs,
            'categories': categories,
            'selected_category_id': category_id,
        },
    )


@admin_required
def admin_products_create(request):
    categories = Category.objects.all().order_by('name')
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES)
        if form.is_valid():
            product = form.save(commit=False)
            if not product.availability:
                product.availability = 'in stock' if product.stock > 0 else 'out of stock'
            product.save()
            messages.success(request, 'Product created successfully')
            return redirect('admin_products_index')
    else:
        form = ProductForm()
    return render(request, 'admin/products/create.html', {'form': form, 'categories': categories})


@admin_required
def admin_products_edit(request, pk):
    product = get_object_or_404(Product, pk=pk)
    categories = Category.objects.all().order_by('name')
    if request.method == 'POST':
        form = ProductForm(request.POST, request.FILES, instance=product)
        if form.is_valid():
            updated = form.save(commit=False)
            if not updated.availability:
                updated.availability = 'in stock' if updated.stock > 0 else 'out of stock'
            updated.save()
            messages.success(request, 'Product updated successfully')
            return redirect('admin_products_index')
    else:
        form = ProductForm(instance=product)
    return render(
        request,
        'admin/products/edit.html',
        {'form': form, 'product': product, 'categories': categories},
    )


@admin_required
@require_POST
def admin_products_delete(request, pk):
    product = get_object_or_404(Product, pk=pk)
    product.soft_delete()
    messages.success(request, 'Product deleted successfully')
    return redirect('admin_products_index')


# --- Categories ---
@admin_required
def admin_categories_index(request):
    categories = Category.objects.order_by('-created_at')
    return render(request, 'admin/categories/index.html', {'categories': categories})


@admin_required
def admin_categories_create(request):
    if request.method == 'POST':
        form = CategoryForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Category created successfully.')
            return redirect('admin_categories_index')
    else:
        form = CategoryForm()
    return render(request, 'admin/categories/create.html', {'form': form})


@admin_required
def admin_categories_edit(request, pk):
    category = get_object_or_404(Category, pk=pk)
    if request.method == 'POST':
        form = CategoryForm(request.POST, instance=category)
        if form.is_valid():
            form.save()
            messages.success(request, 'Category updated successfully.')
            return redirect('admin_categories_index')
    else:
        form = CategoryForm(instance=category)
    return render(request, 'admin/categories/edit.html', {'form': form, 'category': category})


@admin_required
@require_POST
def admin_categories_delete(request, pk):
    category = get_object_or_404(Category, pk=pk)
    category.soft_delete()
    messages.success(request, 'Category deleted successfully.')
    return redirect('admin_categories_index')


# --- Orders ---
@admin_required
def admin_orders_index(request):
    orders = Order.objects.select_related('user').order_by('-created_at')
    return render(request, 'admin/orders/index.html', {'orders': orders})


@admin_required
def admin_orders_show(request, pk):
    order = get_object_or_404(
        Order.objects.select_related('user').prefetch_related('order_items__product'),
        pk=pk,
    )
    return render(request, 'admin/orders/show.html', {'order': order})


@admin_required
@require_POST
def admin_orders_update(request, pk):
    order = get_object_or_404(Order, pk=pk)
    status = (request.POST.get('status') or '').strip()
    if status in {'pending', 'processing', 'completed', 'cancelled'}:
        order.status = status
        order.save(update_fields=['status', 'updated_at'])
        messages.success(request, 'Order status updated successfully')
    else:
        messages.error(request, 'Invalid order status')
    return redirect('admin_orders_show', pk=order.pk)


@admin_required
@require_POST
def admin_orders_delete(request, pk):
    order = get_object_or_404(Order, pk=pk)
    order.soft_delete()
    messages.success(request, 'Order deleted')
    return redirect('admin_orders_index')


# --- Menus ---
@admin_required
def admin_menus_index(request):
    menus = Menu.objects.order_by('order', 'id')
    return render(request, 'admin/menus/index.html', {'menus': menus})


@admin_required
def admin_menus_create(request):
    parents = Menu.objects.filter(parent__isnull=True)
    if request.method == 'POST':
        form = MenuForm(request.POST)
        if form.is_valid():
            menu = form.save(commit=False)
            menu.is_active = 'is_active' in request.POST
            if menu.order is None:
                menu.order = 0
            menu.save()
            messages.success(request, 'Menu created')
            return redirect('admin_menus_index')
    else:
        form = MenuForm()
    return render(request, 'admin/menus/create.html', {'form': form, 'parents': parents})


@admin_required
def admin_menus_edit(request, pk):
    menu = get_object_or_404(Menu, pk=pk)
    parents = Menu.objects.filter(parent__isnull=True).exclude(pk=menu.pk)
    if request.method == 'POST':
        form = MenuForm(request.POST, instance=menu)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.is_active = 'is_active' in request.POST
            if updated.order is None:
                updated.order = 0
            updated.save()
            messages.success(request, 'Menu updated')
            return redirect('admin_menus_index')
    else:
        form = MenuForm(instance=menu)
    return render(request, 'admin/menus/edit.html', {'form': form, 'menu': menu, 'parents': parents})


@admin_required
@require_POST
def admin_menus_delete(request, pk):
    menu = get_object_or_404(Menu, pk=pk)
    menu.delete()
    messages.success(request, 'Menu deleted')
    return redirect('admin_menus_index')


# --- Pages & Beranda ---
@admin_required
def admin_pages_index(request):
    pages_qs = Page.objects.order_by('-created_at')
    paginator = Paginator(pages_qs, 20)
    page_obj = paginator.get_page(request.GET.get('page'))
    return render(request, 'admin/pages/index.html', {'pages': page_obj})


@admin_required
def admin_pages_create(request):
    if request.method == 'POST':
        form = PageForm(request.POST)
        if form.is_valid():
            page = form.save(commit=False)
            page.is_active = 'is_active' in request.POST
            page.save()
            messages.success(request, 'Page created')
            return redirect('admin_pages_index')
    else:
        form = PageForm()
    return render(request, 'admin/pages/create.html', {'form': form})


@admin_required
def admin_pages_edit(request, pk):
    page = get_object_or_404(Page, pk=pk)
    if request.method == 'POST':
        form = PageForm(request.POST, instance=page)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.is_active = 'is_active' in request.POST
            updated.save()
            messages.success(request, 'Page updated')
            return redirect('admin_pages_index')
    else:
        form = PageForm(instance=page)
    return render(request, 'admin/pages/edit.html', {'form': form, 'page': page})


@admin_required
def admin_beranda_edit(request):
    page, _ = Page.objects.get_or_create(
        slug='home',
        defaults={'title': 'Beranda', 'content': '', 'is_active': True},
    )
    if request.method == 'POST':
        form = PageForm(request.POST, instance=page)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.is_active = 'is_active' in request.POST
            updated.save()
            messages.success(request, 'Beranda updated')
            return redirect('admin_pages_index')
    else:
        form = PageForm(instance=page)
    return render(request, 'admin/pages/edit.html', {'form': form, 'page': page})


@admin_required
@require_POST
def admin_pages_delete(request, pk):
    page = get_object_or_404(Page, pk=pk)
    page.delete()
    messages.success(request, 'Page deleted')
    return redirect('admin_pages_index')


# --- News ---
@admin_required
def admin_news_index(request):
    news_list = News.objects.order_by('-created_at')
    return render(request, 'admin/news/index.html', {'news': news_list})


@admin_required
def admin_news_create(request):
    if request.method == 'POST':
        form = NewsForm(request.POST, request.FILES)
        if form.is_valid():
            article = form.save(commit=False)
            article.slug = f"{slugify(article.title) or 'news'}-{int(time.time())}"
            article.is_published = 'is_published' in request.POST
            article.save()
            messages.success(request, 'News created successfully')
            return redirect('admin_news_index')
    else:
        form = NewsForm()
    return render(request, 'admin/news/create.html', {'form': form})


@admin_required
def admin_news_edit(request, pk):
    article = get_object_or_404(News, pk=pk)
    old_title = article.title
    if request.method == 'POST':
        form = NewsForm(request.POST, request.FILES, instance=article)
        if form.is_valid():
            updated = form.save(commit=False)
            if updated.title != old_title:
                updated.slug = f"{slugify(updated.title) or 'news'}-{int(time.time())}"
            updated.is_published = 'is_published' in request.POST
            updated.save()
            messages.success(request, 'News updated successfully')
            return redirect('admin_news_index')
    else:
        form = NewsForm(instance=article)
    return render(request, 'admin/news/edit.html', {'form': form, 'news': article})


@admin_required
@require_POST
def admin_news_delete(request, pk):
    article = get_object_or_404(News, pk=pk)
    article.delete()
    messages.success(request, 'News deleted successfully')
    return redirect('admin_news_index')


# --- Careers ---
@admin_required
def admin_careers_index(request):
    careers = Career.objects.order_by('-created_at')
    return render(request, 'admin/careers/index.html', {'careers': careers})


@admin_required
def admin_careers_create(request):
    if request.method == 'POST':
        form = CareerForm(request.POST)
        if form.is_valid():
            career = form.save(commit=False)
            career.slug = slugify(career.title) or f'career-{int(time.time())}'
            career.is_active = 'is_active' in request.POST
            career.save()
            messages.success(request, 'Career created successfully.')
            return redirect('admin_careers_index')
    else:
        form = CareerForm()
    return render(request, 'admin/careers/create.html', {'form': form})


@admin_required
def admin_careers_edit(request, pk):
    career = get_object_or_404(Career, pk=pk)
    if request.method == 'POST':
        form = CareerForm(request.POST, instance=career)
        if form.is_valid():
            updated = form.save(commit=False)
            updated.slug = slugify(updated.title) or career.slug
            updated.is_active = 'is_active' in request.POST
            updated.save()
            messages.success(request, 'Career updated successfully.')
            return redirect('admin_careers_index')
    else:
        form = CareerForm(instance=career)
    return render(request, 'admin/careers/edit.html', {'form': form, 'career': career})


@admin_required
@require_POST
def admin_careers_delete(request, pk):
    career = get_object_or_404(Career, pk=pk)
    career.delete()
    messages.success(request, 'Career deleted successfully.')
    return redirect('admin_careers_index')


# --- Users ---
@admin_required
def admin_users_index(request):
    users = User.objects.order_by('-created_at')
    return render(request, 'admin/users/index.html', {'users': users})


@admin_required
def admin_users_create(request):
    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        email = (request.POST.get('email') or '').strip().lower()
        role = (request.POST.get('role') or 'customer').strip()
        password = request.POST.get('password') or ''

        errors = []
        if not name:
            errors.append('Name is required.')
        if not email:
            errors.append('Email is required.')
        elif User.objects.filter(email=email).exists():
            errors.append('Email already exists.')
        if len(password) < 6:
            errors.append('Password must be at least 6 characters.')

        if not errors:
            User.objects.create_user(
                email=email,
                name=name,
                password=password,
                role=role,
                is_staff=(role in ('admin', 'super_admin')),
                email_verified_at=timezone.now(),
            )
            messages.success(request, 'User created successfully.')
            return redirect('admin_users_index')
        return render(request, 'admin/users/create.html', {'errors_list': errors})

    return render(request, 'admin/users/create.html')


@admin_required
def admin_users_edit(request, pk):
    target_user = get_object_or_404(User, pk=pk)
    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        email = (request.POST.get('email') or '').strip().lower()
        role = (request.POST.get('role') or 'customer').strip()
        password = request.POST.get('password') or ''

        errors = []
        if not name:
            errors.append('Name is required.')
        if not email:
            errors.append('Email is required.')
        elif User.objects.filter(email=email).exclude(pk=target_user.pk).exists():
            errors.append('Email already exists.')
        if password and len(password) < 6:
            errors.append('Password must be at least 6 characters.')

        if not errors:
            target_user.name = name
            target_user.email = email
            target_user.role = role
            target_user.is_staff = role in ('admin', 'super_admin')
            if password:
                target_user.set_password(password)
            target_user.save()
            messages.success(request, 'User updated successfully.')
            return redirect('admin_users_index')
        return render(request, 'admin/users/edit.html', {'target_user': target_user, 'errors_list': errors})

    return render(request, 'admin/users/edit.html', {'target_user': target_user})


@admin_required
@require_POST
def admin_users_delete(request, pk):
    target_user = get_object_or_404(User, pk=pk)
    if target_user.pk == request.user.pk:
        messages.error(request, 'You cannot delete your own active admin account.')
        return redirect('admin_users_index')
    target_user.delete()
    messages.success(request, 'User deleted successfully.')
    return redirect('admin_users_index')


# --- Kasir Accounts ---
@admin_required
def admin_kasir_index(request):
    kasirs = User.objects.filter(role__in=['kasir', 'cashier']).order_by('-created_at')
    return render(request, 'admin/kasir/index.html', {'kasirs': kasirs})


@admin_required
def admin_kasir_create(request):
    if request.method == 'POST':
        name = (request.POST.get('name') or '').strip()
        email = (request.POST.get('email') or '').strip().lower()
        password = request.POST.get('password') or ''
        password_confirmation = request.POST.get('password_confirmation') or ''

        errors = []
        if not name:
            errors.append('Nama kasir wajib diisi.')
        if not email:
            errors.append('Email kasir wajib diisi.')
        elif User.objects.filter(email=email).exists():
            errors.append('Email sudah terdaftar. Gunakan email lain.')
        if len(password) < 6:
            errors.append('Password minimal 6 karakter.')
        if password != password_confirmation:
            errors.append('Konfirmasi password tidak cocok.')

        if not errors:
            User.objects.create_user(
                email=email,
                name=name,
                password=password,
                role='kasir',
                is_staff=False,
                email_verified_at=timezone.now(),
            )
            messages.success(request, f'Akun kasir "{name}" berhasil ditambahkan.')
            return redirect('admin_kasir_index')

        return render(
            request,
            'admin/kasir/create.html',
            {
                'errors_list': errors,
                'old_name': name,
                'old_email': email,
            },
        )

    return render(request, 'admin/kasir/create.html')


# --- Promos ---
@admin_required
def admin_promos_index(request):
    promos = Promo.objects.order_by('-created_at')
    return render(request, 'admin/promos/index.html', {'promos': promos})


@admin_required
def admin_promos_create(request):
    if request.method == 'POST':
        form = PromoForm(request.POST)
        if form.is_valid():
            form.save()
            messages.success(request, 'Promo created successfully.')
            return redirect('admin_promos_index')
    else:
        form = PromoForm()
    return render(request, 'admin/promos/create.html', {'form': form})


@admin_required
def admin_promos_edit(request, pk):
    promo = get_object_or_404(Promo, pk=pk)
    if request.method == 'POST':
        form = PromoForm(request.POST, instance=promo)
        if form.is_valid():
            form.save()
            messages.success(request, 'Promo updated successfully.')
            return redirect('admin_promos_index')
    else:
        form = PromoForm(instance=promo)
    return render(request, 'admin/promos/edit.html', {'form': form, 'promo': promo})


@admin_required
@require_POST
def admin_promos_delete(request, pk):
    promo = get_object_or_404(Promo, pk=pk)
    promo.soft_delete()
    messages.success(request, 'Promo deleted successfully.')
    return redirect('admin_promos_index')


# --- Sales Reports ---
@admin_required
def admin_reports_index(request):
    now = timezone.localtime(timezone.now())
    current_year = now.year

    raw_year = request.GET.get('year')
    try:
        selected_year = int(raw_year) if raw_year else current_year
    except ValueError:
        selected_year = current_year

    order_years = {timezone.localtime(dt).year for dt in Order.objects.values_list('created_at', flat=True)}
    order_years.add(current_year)
    order_years.add(selected_year)
    available_years = sorted(order_years, reverse=True)

    monthly_data = _build_monthly_sales(selected_year)

    raw_month = request.GET.get('month')
    try:
        selected_month = int(raw_month) if raw_month else now.month
    except ValueError:
        selected_month = now.month
    selected_month = min(max(selected_month, 1), 12)
    available_months = [
        {'num': i, 'label': MONTH_FULL_LABELS[i - 1]}
        for i in range(1, 13)
    ]

    if raw_month:
        default_start, default_end = _month_date_bounds(selected_year, selected_month)
    else:
        default_start = now.replace(day=1).date()
        default_end = now.date()

    raw_start = request.GET.get('start_date')
    raw_end = request.GET.get('end_date')

    try:
        start_date = datetime.strptime(raw_start, '%Y-%m-%d').date() if raw_start else default_start
    except ValueError:
        start_date = default_start

    try:
        end_date = datetime.strptime(raw_end, '%Y-%m-%d').date() if raw_end else default_end
    except ValueError:
        end_date = default_end

    tz = timezone.get_current_timezone()
    start_dt = timezone.make_aware(datetime.combine(start_date, dt_time.min), tz)
    end_dt = timezone.make_aware(datetime.combine(end_date, dt_time.max), tz)

    orders = (
        Order.objects.select_related('user', 'confirmed_by')
        .filter(created_at__range=(start_dt, end_dt), status='completed')
        .order_by('-created_at')
    )
    total_revenue = orders.aggregate(total=Sum('total_amount'))['total'] or 0
    total_orders = orders.count()

    return render(
        request,
        'admin/reports/index.html',
        {
            'orders': orders,
            'total_revenue': total_revenue,
            'total_orders': total_orders,
            'start_date': start_date,
            'end_date': end_date,
            'selected_year': selected_year,
            'selected_month': selected_month,
            'available_years': available_years,
            'available_months': available_months,
            **monthly_data,
        },
    )


@admin_required
def admin_reports_export_excel(request):
    """Download the monthly sales report as an Excel (.xlsx) file."""
    now = timezone.localtime(timezone.now())

    try:
        year = int(request.GET.get('year') or now.year)
    except ValueError:
        year = now.year

    try:
        month = int(request.GET.get('month') or now.month)
    except ValueError:
        month = now.month
    month = min(max(month, 1), 12)

    start_date, end_date = _month_date_bounds(year, month)

    raw_start = request.GET.get('start_date')
    raw_end = request.GET.get('end_date')
    try:
        if raw_start:
            start_date = datetime.strptime(raw_start, '%Y-%m-%d').date()
    except ValueError:
        pass
    try:
        if raw_end:
            end_date = datetime.strptime(raw_end, '%Y-%m-%d').date()
    except ValueError:
        pass
    if end_date < start_date:
        start_date, end_date = end_date, start_date

    content = build_monthly_excel(year, month, start_date, end_date)
    filename = f'laporan-penjualan-bulanan-{year}-{month:02d}.xlsx'
    response = HttpResponse(
        content,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )
    response['Content-Disposition'] = f'attachment; filename="{filename}"'
    return response
