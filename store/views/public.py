"""Public-facing views (homepage, menu, CMS pages, product list/detail)."""
from django.shortcuts import get_object_or_404, render
from ..decorators import customer_required
from ..models import Cart, Menu, News, Order, Page, Product


def home(request):
    news = News.objects.filter(is_published=True).order_by('-created_at')[:3]
    products = Product.objects.select_related('category').order_by('-created_at')[:8]

    page = Page.objects.filter(slug='home', is_active=True).first()
    if page:
        return render(request, 'pages/show.html', {'page': page, 'news': news, 'products': products})

    return render(request, 'app.html', {'news': news, 'products': products})


def menu_view(request):
    menus = Menu.objects.filter(is_active=True).order_by('order', 'id')
    products = Product.objects.select_related('category').order_by('-created_at')
    category_id = request.GET.get('category')
    if category_id:
        products = products.filter(category_id=category_id)
    return render(request, 'menu.html', {'menus': menus, 'products': products})


def page_show(request, slug):
    page = get_object_or_404(Page, slug=slug)
    return render(request, 'pages/show.html', {'page': page})


def products_public(request):
    menus = Menu.objects.filter(is_active=True).order_by('order', 'id')
    products = Product.objects.select_related('category').order_by('-created_at')
    return render(request, 'menu.html', {'menus': menus, 'products': products})


def product_detail(request, pk):
    product = get_object_or_404(Product.objects.select_related('category'), pk=pk)
    return render(request, 'products/show.html', {'product': product})


@customer_required
def customer_dashboard(request):
    products = Product.objects.select_related('category').order_by('-created_at')[:8]
    recent_orders = Order.objects.filter(user=request.user).order_by('-created_at')[:5]
    cart_items_count = sum(Cart.objects.filter(user=request.user).values_list('quantity', flat=True))
    return render(
        request,
        'customer/dashboard.html',
        {
            'products': products,
            'recent_orders': recent_orders,
            'cart_items_count': cart_items_count,
        },
    )
