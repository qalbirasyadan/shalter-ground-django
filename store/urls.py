"""URL routing for Shalter Ground POS Django application."""
from django.shortcuts import redirect
from django.urls import path

from .views import admin as admin_views
from .views import auth as auth_views
from .views import kasir as kasir_views


def pos_root(request):
    """Redirect root URL directly to POS/Admin or Login."""
    if request.user.is_authenticated:
        if request.user.is_admin:
            return redirect('admin_dashboard')
        if request.user.is_kasir:
            return redirect('kasir_pos')
    return redirect('login')


urlpatterns = [
    # Root -> Login / POS / Admin
    path('', pos_root, name='home'),

    # Authentication (staff only; customer registration & online ordering disabled)
    path('login/', auth_views.login_view, name='login'),
    path('logout/', auth_views.logout_view, name='logout'),
    path('forgot-password/', auth_views.forgot_password_view, name='password_request'),
    path('reset-password/<uidb64>/<token>/', auth_views.reset_password_view, name='password_reset_confirm'),

    # Kasir / POS Panel
    path('kasir/', lambda request: redirect('kasir_pos'), name='kasir_root'),
    path('kasir/pos/', kasir_views.kasir_pos, name='kasir_pos'),
    path('kasir/pos/checkout/', kasir_views.kasir_pos_checkout, name='kasir_pos_checkout'),
    path('kasir/pos/midtrans/confirm/<int:pk>/', kasir_views.kasir_midtrans_confirm, name='kasir_midtrans_confirm'),
    path('kasir/pos/midtrans/simulate/<int:pk>/', kasir_views.kasir_midtrans_simulate, name='kasir_midtrans_simulate'),
    path('midtrans/notification/', kasir_views.midtrans_notification, name='midtrans_notification'),
    path('kasir/pos/promo-check/', kasir_views.kasir_check_promo, name='kasir_check_promo'),
    path('kasir/pos/receipt/<int:pk>/', kasir_views.kasir_receipt, name='kasir_receipt'),
    path('kasir/dashboard/', kasir_views.kasir_dashboard, name='kasir_dashboard'),
    path('kasir/orders/', kasir_views.kasir_orders_index, name='kasir_orders_index'),
    path('kasir/orders/<int:pk>/', kasir_views.kasir_orders_show, name='kasir_orders_show'),
    path('kasir/orders/<int:pk>/update/', kasir_views.kasir_order_update, name='kasir_orders_update'),

    # Admin / Owner Panel
    path('admin/', lambda request: redirect('admin_dashboard'), name='admin_root'),
    path('admin/dashboard/', admin_views.admin_dashboard, name='admin_dashboard'),

    path('admin/products/', admin_views.admin_products_index, name='admin_products_index'),
    path('admin/products/create/', admin_views.admin_products_create, name='admin_products_create'),
    path('admin/products/<int:pk>/edit/', admin_views.admin_products_edit, name='admin_products_edit'),
    path('admin/products/<int:pk>/delete/', admin_views.admin_products_delete, name='admin_products_destroy'),

    path('admin/categories/', admin_views.admin_categories_index, name='admin_categories_index'),
    path('admin/categories/create/', admin_views.admin_categories_create, name='admin_categories_create'),
    path('admin/categories/<int:pk>/edit/', admin_views.admin_categories_edit, name='admin_categories_edit'),
    path('admin/categories/<int:pk>/delete/', admin_views.admin_categories_delete, name='admin_categories_destroy'),

    path('admin/orders/', admin_views.admin_orders_index, name='admin_orders_index'),
    path('admin/orders/<int:pk>/', admin_views.admin_orders_show, name='admin_orders_show'),
    path('admin/orders/<int:pk>/update/', admin_views.admin_orders_update, name='admin_orders_update'),
    path('admin/orders/<int:pk>/delete/', admin_views.admin_orders_delete, name='admin_orders_destroy'),

    path('admin/users/', admin_views.admin_users_index, name='admin_users_index'),
    path('admin/users/create/', admin_views.admin_users_create, name='admin_users_create'),
    path('admin/users/<int:pk>/edit/', admin_views.admin_users_edit, name='admin_users_edit'),
    path('admin/users/<int:pk>/delete/', admin_views.admin_users_delete, name='admin_users_destroy'),

    path('admin/kasir/', admin_views.admin_kasir_index, name='admin_kasir_index'),
    path('admin/kasir/create/', admin_views.admin_kasir_create, name='admin_kasir_create'),

    path('admin/promos/', admin_views.admin_promos_index, name='admin_promos_index'),
    path('admin/promos/create/', admin_views.admin_promos_create, name='admin_promos_create'),
    path('admin/promos/<int:pk>/edit/', admin_views.admin_promos_edit, name='admin_promos_edit'),
    path('admin/promos/<int:pk>/delete/', admin_views.admin_promos_delete, name='admin_promos_destroy'),

    path('admin/reports/', admin_views.admin_reports_index, name='admin_reports_index'),
    path('admin/reports/export-excel/', admin_views.admin_reports_export_excel, name='admin_reports_export_excel'),
]
