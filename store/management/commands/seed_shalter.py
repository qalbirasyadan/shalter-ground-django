"""Seed initial users, categories, products, menus, and news matching Laravel seeders."""
from django.core.management.base import BaseCommand
from django.utils import timezone

from store.models import Category, Menu, News, Product, User


class Command(BaseCommand):
    help = 'Seed initial Shalter Ground accounts and sample catalog data.'

    def handle(self, *args, **options):
        admin_user, created_admin = User.objects.get_or_create(
            email='superadmin@example.com',
            defaults={
                'name': 'Super Admin',
                'role': 'admin',
                'is_staff': True,
                'is_superuser': True,
                'email_verified_at': timezone.now(),
            },
        )
        if created_admin:
            admin_user.set_password('password')
            admin_user.save()

        kasir_user, created_kasir = User.objects.get_or_create(
            email='kasir@example.com',
            defaults={
                'name': 'Kasir',
                'role': 'kasir',
                'email_verified_at': timezone.now(),
            },
        )
        if created_kasir:
            kasir_user.set_password('password')
            kasir_user.save()

        customer_user, created_cust = User.objects.get_or_create(
            email='customer@example.com',
            defaults={
                'name': 'Customer Demo',
                'role': 'customer',
                'email_verified_at': timezone.now(),
            },
        )
        if created_cust:
            customer_user.set_password('password')
            customer_user.save()

        coffee_cat, _ = Category.objects.get_or_create(name='Coffee')
        snack_cat, _ = Category.objects.get_or_create(name='Snacks')

        Menu.objects.get_or_create(title='All Menu', defaults={'url': '/menu/', 'order': 1, 'is_active': True})
        Menu.objects.get_or_create(
            title='Coffee',
            defaults={'url': f'/menu/?category={coffee_cat.id}', 'order': 2, 'is_active': True},
        )
        Menu.objects.get_or_create(
            title='Snacks',
            defaults={'url': f'/menu/?category={snack_cat.id}', 'order': 3, 'is_active': True},
        )

        if not Product.objects.exists():
            Product.objects.create(
                name='Shalter Signature Latte',
                description='Espresso house blend with creamy steamed milk and palm sugar.',
                category=coffee_cat,
                price=28000,
                stock=50,
            )
            Product.objects.create(
                name='Americano Iced',
                description='Double shot arabica espresso over crystal ice.',
                category=coffee_cat,
                price=22000,
                stock=40,
            )
            Product.objects.create(
                name='Crispy Truffle Fries',
                description='Golden french fries tossed in truffle oil and parmesan.',
                category=snack_cat,
                price=25000,
                stock=30,
            )

        if not News.objects.exists():
            News.objects.create(
                title='Grand Opening Shalter Ground',
                slug='grand-opening-shalter-ground',
                content='Welcome to Shalter Ground! Enjoy handcrafted coffee, signature snacks, and fast OTP pickup ordering.',
                is_published=True,
            )

        self.stdout.write(self.style.SUCCESS('Seeded Shalter Ground initial data successfully.'))
