"""Database models for Shalter Ground, migrated from Laravel Eloquent models."""
from django.contrib.auth.models import AbstractBaseUser, BaseUserManager, PermissionsMixin
from django.db import models
from django.utils import timezone
from django.utils.text import slugify


class ActiveManager(models.Manager):
    """Default manager that excludes soft-deleted rows."""

    def get_queryset(self):
        return super().get_queryset().filter(deleted_at__isnull=True)


class SoftDeleteModel(models.Model):
    """Abstract base model providing Laravel-style soft deletes."""

    deleted_at = models.DateTimeField(null=True, blank=True)

    objects = ActiveManager()
    all_objects = models.Manager()

    class Meta:
        abstract = True

    def soft_delete(self):
        self.deleted_at = timezone.now()
        self.save(update_fields=['deleted_at'])


class UserManager(BaseUserManager):
    """Custom manager using email as the unique login identifier."""

    def create_user(self, email, name, password=None, **extra_fields):
        if not email:
            raise ValueError('Email is required')
        email = self.normalize_email(email)
        extra_fields.setdefault('role', 'customer')
        user = self.model(email=email, name=name, **extra_fields)
        user.set_password(password)
        user.save(using=self._db)
        return user

    def create_superuser(self, email, name, password=None, **extra_fields):
        extra_fields.setdefault('role', 'admin')
        extra_fields.setdefault('is_staff', True)
        extra_fields.setdefault('is_superuser', True)
        extra_fields.setdefault('email_verified_at', timezone.now())
        return self.create_user(email, name, password, **extra_fields)


class User(AbstractBaseUser, PermissionsMixin):
    ROLE_CHOICES = [
        ('admin', 'Admin'),
        ('super_admin', 'Super Admin'),
        ('kasir', 'Kasir'),
        ('customer', 'Customer'),
        ('guest', 'Guest'),
    ]

    name = models.CharField(max_length=255)
    email = models.EmailField(unique=True)
    email_verified_at = models.DateTimeField(null=True, blank=True)
    role = models.CharField(max_length=32, choices=ROLE_CHOICES, default='customer')
    image = models.ImageField(upload_to='users/', null=True, blank=True)
    verification_code = models.CharField(max_length=16, null=True, blank=True)
    is_active = models.BooleanField(default=True)
    is_staff = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    objects = UserManager()

    USERNAME_FIELD = 'email'
    REQUIRED_FIELDS = ['name']

    class Meta:
        db_table = 'users'

    def __str__(self):
        return f'{self.name} ({self.email})'

    @property
    def is_admin(self) -> bool:
        return self.is_superuser or (self.role or '').lower() in ('admin', 'super_admin')

    @property
    def is_kasir(self) -> bool:
        return (self.role or '').lower() in ('kasir', 'cashier')

    @property
    def is_customer(self) -> bool:
        return not self.is_admin and not self.is_kasir

    @property
    def has_verified_email(self) -> bool:
        return self.email_verified_at is not None


class Category(SoftDeleteModel):
    name = models.CharField(max_length=255)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'categories'
        verbose_name_plural = 'Categories'

    def __str__(self):
        return self.name


class Product(SoftDeleteModel):
    AVAILABILITY_CHOICES = [
        ('in stock', 'In Stock'),
        ('out of stock', 'Out of Stock'),
    ]

    name = models.CharField(max_length=255)
    description = models.TextField(blank=True, default='')
    category = models.ForeignKey(Category, on_delete=models.CASCADE, related_name='products')
    availability = models.CharField(max_length=20, choices=AVAILABILITY_CHOICES, default='in stock')
    price = models.PositiveIntegerField()
    stock = models.IntegerField(default=0)
    image = models.ImageField(upload_to='products/', null=True, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'products'

    def __str__(self):
        return self.name

    @property
    def image_url(self) -> str:
        if self.image:
            return self.image.url
        return ''


class Promo(SoftDeleteModel):
    code = models.CharField(max_length=100, unique=True)
    description = models.TextField(blank=True, default='')
    discount_percentage = models.IntegerField()
    valid_until = models.DateField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'promos'

    def __str__(self):
        return f'{self.code} ({self.discount_percentage}%)'


class Order(SoftDeleteModel):
    ORDER_TYPE_CHOICES = [
        ('dine-in', 'Dine In'),
        ('take_away', 'Take Out'),
        ('pickup', 'Pick Up'),
        ('delivery', 'Delivery'),
        ('dine_in', 'Dine In'),
    ]

    PAYMENT_METHOD_CHOICES = [
        ('cash', 'Cash / Pay at Counter'),
        ('qris', 'QRIS / E-Wallet'),
        ('transfer', 'Bank Transfer'),
        ('bank_transfer', 'Bank Transfer'),
    ]

    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('paid', 'Paid'),
        ('processing', 'Processing'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
    ]

    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='orders')
    order_type = models.CharField(max_length=20, choices=ORDER_TYPE_CHOICES)
    guest_name = models.CharField(max_length=255, null=True, blank=True)
    guest_phone = models.CharField(max_length=30, null=True, blank=True)
    total_amount = models.PositiveIntegerField()
    payment_method = models.CharField(max_length=20, choices=PAYMENT_METHOD_CHOICES)
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    otp_code = models.CharField(max_length=6, null=True, blank=True)
    otp_expires_at = models.DateTimeField(null=True, blank=True)
    confirmed_at = models.DateTimeField(null=True, blank=True)
    confirmed_by = models.ForeignKey(
        User,
        on_delete=models.SET_NULL,
        null=True,
        blank=True,
        related_name='confirmed_orders',
    )
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'orders'

    def __str__(self):
        return f'Order #{self.order_code}'

    @property
    def order_code(self) -> str:
        if not self.user_id:
            return f'G-{self.id}'
        return str(self.id)

    @property
    def customer_display_name(self) -> str:
        if self.user:
            return self.user.name
        if self.guest_name:
            return f'{self.guest_name} (Guest)'
        return 'Guest'


class OrderItem(models.Model):
    order = models.ForeignKey(Order, on_delete=models.CASCADE, related_name='order_items')
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='order_items')
    qty = models.PositiveIntegerField()
    price = models.PositiveIntegerField()
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'order_items'

    @property
    def line_total(self) -> int:
        return self.qty * self.price


class Cart(models.Model):
    user = models.ForeignKey(User, on_delete=models.SET_NULL, null=True, blank=True, related_name='cart_items')
    session_id = models.CharField(max_length=255, null=True, blank=True, db_index=True)
    product = models.ForeignKey(Product, on_delete=models.CASCADE, related_name='cart_items')
    quantity = models.PositiveIntegerField(default=1)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'carts'

    @property
    def line_total(self) -> int:
        return self.quantity * self.product.price


class Page(models.Model):
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    content = models.TextField(blank=True, default='')
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'pages'

    def __str__(self):
        return self.title


class Menu(models.Model):
    title = models.CharField(max_length=255)
    url = models.CharField(max_length=255, blank=True, default='')
    parent = models.ForeignKey('self', on_delete=models.SET_NULL, null=True, blank=True, related_name='children')
    order = models.IntegerField(default=0)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'menus'
        ordering = ['order', 'id']

    def __str__(self):
        return self.title


class News(models.Model):
    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    content = models.TextField()
    image = models.ImageField(upload_to='news/', null=True, blank=True)
    is_published = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'news'
        verbose_name_plural = 'News'

    def __str__(self):
        return self.title

    @property
    def image_url(self) -> str:
        if self.image:
            return self.image.url
        return ''


class Career(models.Model):
    TYPE_CHOICES = [
        ('Full-Time', 'Full-Time'),
        ('Part-Time', 'Part-Time'),
        ('Freelance', 'Freelance'),
        ('Internship', 'Internship'),
    ]

    title = models.CharField(max_length=255)
    slug = models.SlugField(max_length=255, unique=True)
    type = models.CharField(max_length=50, choices=TYPE_CHOICES, default='Full-Time')
    location = models.CharField(max_length=255, blank=True, default='')
    description = models.TextField()
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)

    class Meta:
        db_table = 'careers'

    def save(self, *args, **kwargs):
        if not self.slug:
            base = slugify(self.title) or 'career'
            candidate = base
            counter = 1
            while Career.objects.filter(slug=candidate).exclude(pk=self.pk).exists():
                candidate = f'{base}-{counter}'
                counter += 1
            self.slug = candidate
        super().save(*args, **kwargs)

    def __str__(self):
        return self.title
