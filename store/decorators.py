"""Role-based access decorators equivalent to Laravel IsAdmin, IsCashier, and IsCustomer."""
from functools import wraps
from django.contrib.auth.decorators import login_required
from django.core.exceptions import PermissionDenied


def admin_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_admin:
            raise PermissionDenied('Admin access required.')
        return view_func(request, *args, **kwargs)

    return _wrapped


def kasir_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not (request.user.is_kasir or request.user.is_admin):
            raise PermissionDenied('Kasir access required.')
        return view_func(request, *args, **kwargs)

    return _wrapped


def customer_required(view_func):
    @login_required
    @wraps(view_func)
    def _wrapped(request, *args, **kwargs):
        if not request.user.is_customer:
            raise PermissionDenied('Customer access required.')
        return view_func(request, *args, **kwargs)

    return _wrapped
