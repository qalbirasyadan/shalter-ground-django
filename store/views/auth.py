"""Authentication, email verification, and password reset views."""
import logging
import random
from django.contrib import messages
from django.contrib.auth import authenticate, login, logout
from django.contrib.auth.decorators import login_required
from django.contrib.auth.tokens import default_token_generator
from django.core.mail import send_mail
from django.conf import settings
from django.shortcuts import redirect, render
from django.template.loader import render_to_string
from django.urls import reverse
from django.utils import timezone
from django.utils.encoding import force_bytes, force_str
from django.utils.http import urlsafe_base64_decode, urlsafe_base64_encode

from ..forms import RegisterForm
from ..models import Cart, User

logger = logging.getLogger(__name__)


def _send_verification_email(email: str, code: str) -> None:
    try:
        html_message = render_to_string('emails/verification.html', {'code': code})
        send_mail(
            subject='Verification Code - Shalter Ground',
            message=f'Your Shalter Ground verification code is: {code}',
            from_email=settings.DEFAULT_FROM_EMAIL,
            recipient_list=[email],
            html_message=html_message,
            fail_silently=False,
        )
    except Exception as exc:
        logger.error('Mail send failed: %s', exc)


def _merge_guest_cart(session_key: str | None, user: User) -> None:
    if not session_key:
        return
    guest_carts = Cart.objects.filter(session_id=session_key, user__isnull=True)
    for guest_cart in guest_carts:
        existing = Cart.objects.filter(user=user, product=guest_cart.product).first()
        if existing:
            existing.quantity += guest_cart.quantity
            existing.save(update_fields=['quantity', 'updated_at'])
            guest_cart.delete()
        else:
            guest_cart.user = user
            guest_cart.session_id = None
            guest_cart.save(update_fields=['user', 'session_id', 'updated_at'])


def login_view(request):
    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip().lower()
        password = request.POST.get('password') or ''
        remember = bool(request.POST.get('remember'))

        if not request.session.session_key:
            request.session.create()
        old_session_key = request.session.session_key

        user = authenticate(request, username=email, password=password)
        if user is None:
            return render(
                request,
                'login.html',
                {
                    'errors_list': ['Email atau password salah'],
                    'old_email': email,
                },
            )

        if not (user.is_admin or user.is_kasir):
            return render(
                request,
                'login.html',
                {
                    'errors_list': ['Akun ini tidak memiliki akses ke sistem POS. Hubungi admin.'],
                    'old_email': email,
                },
            )

        login(request, user)
        if not remember:
            request.session.set_expiry(0)

        if user.is_admin:
            return redirect('admin_dashboard')
        return redirect('kasir_pos')

    if request.user.is_authenticated:
        if request.user.is_admin:
            return redirect('admin_dashboard')
        if request.user.is_kasir:
            return redirect('kasir_pos')

    return render(request, 'login.html')


def register_view(request):
    if request.method == 'POST':
        form = RegisterForm(request.POST)
        if form.is_valid():
            code = str(random.randint(100000, 999999))
            user = User.objects.create_user(
                email=form.cleaned_data['email'],
                name=form.cleaned_data['name'],
                password=form.cleaned_data['password'],
                role='customer',
                verification_code=code,
            )
            _send_verification_email(user.email, code)
            login(request, user)
            return redirect('verification_notice')

        errors_list = []
        for field_errors in form.errors.values():
            errors_list.extend(field_errors)
        return render(
            request,
            'register.html',
            {
                'errors_list': errors_list,
                'old_name': request.POST.get('name', ''),
                'old_email': request.POST.get('email', ''),
            },
        )

    return render(request, 'register.html')


@login_required
def verify_email_view(request):
    if request.method == 'POST':
        code = (request.POST.get('code') or '').strip()
        if not code.isdigit():
            return render(
                request,
                'auth/verify.html',
                {'errors_list': ['Verification code must be numeric.']},
            )
        if request.user.verification_code == code:
            request.user.verification_code = None
            request.user.email_verified_at = timezone.now()
            request.user.save(update_fields=['verification_code', 'email_verified_at'])
            messages.success(request, 'Email verified successfully!')
            return redirect('home')
        return render(
            request,
            'auth/verify.html',
            {'errors_list': ['Invalid verification code.']},
        )

    return render(request, 'auth/verify.html')


@login_required
def resend_verification_view(request):
    if request.method == 'POST':
        if request.user.has_verified_email:
            return redirect('home')
        code = str(random.randint(100000, 999999))
        request.user.verification_code = code
        request.user.save(update_fields=['verification_code'])
        _send_verification_email(request.user.email, code)
        messages.success(request, 'Verification code resent!')
    return redirect('verification_notice')


def logout_view(request):
    if request.method == 'POST':
        logout(request)
    return redirect('login')


def forgot_password_view(request):
    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip().lower()
        user = User.objects.filter(email=email).first()
        if not user:
            return render(
                request,
                'auth/forgot-password.html',
                {
                    'errors_list': ['We could not find a user with that email address.'],
                    'old_email': email,
                },
            )

        uid = urlsafe_base64_encode(force_bytes(user.pk))
        token = default_token_generator.make_token(user)
        reset_url = request.build_absolute_uri(
            reverse('password_reset_confirm', kwargs={'uidb64': uid, 'token': token})
        )
        try:
            send_mail(
                subject='Reset Password - Shalter Ground',
                message=f'Click the link below to reset your password:\n{reset_url}',
                from_email=settings.DEFAULT_FROM_EMAIL,
                recipient_list=[user.email],
                fail_silently=False,
            )
        except Exception as exc:
            logger.error('Password reset mail failed: %s', exc)

        return render(
            request,
            'auth/forgot-password.html',
            {'status_msg': 'We have emailed your password reset link!'},
        )

    return render(request, 'auth/forgot-password.html')


def reset_password_view(request, uidb64, token):
    try:
        uid = force_str(urlsafe_base64_decode(uidb64))
        user = User.objects.get(pk=uid)
    except (TypeError, ValueError, OverflowError, User.DoesNotExist):
        user = None

    if user is None or not default_token_generator.check_token(user, token):
        return render(
            request,
            'auth/reset-password.html',
            {
                'errors_list': ['This password reset token is invalid or has expired.'],
                'uidb64': uidb64,
                'token': token,
            },
        )

    if request.method == 'POST':
        email = (request.POST.get('email') or '').strip().lower()
        password = request.POST.get('password') or ''
        password_confirmation = request.POST.get('password_confirmation') or ''
        errors_list = []

        if email != user.email.lower():
            errors_list.append('Email does not match the reset request.')
        if len(password) < 8:
            errors_list.append('Password must be at least 8 characters.')
        if password != password_confirmation:
            errors_list.append('Password confirmation does not match.')

        if errors_list:
            return render(
                request,
                'auth/reset-password.html',
                {
                    'errors_list': errors_list,
                    'uidb64': uidb64,
                    'token': token,
                    'old_email': email,
                },
            )

        user.set_password(password)
        user.save()
        messages.success(request, 'Your password has been reset!')
        return redirect('login')

    return render(
        request,
        'auth/reset-password.html',
        {'uidb64': uidb64, 'token': token, 'old_email': user.email},
    )
