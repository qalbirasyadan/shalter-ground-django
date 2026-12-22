from django.contrib import admin
from .models import Career, Cart, Category, Menu, News, Order, OrderItem, Page, Product, Promo, User

admin.site.register(User)
admin.site.register(Category)
admin.site.register(Product)
admin.site.register(Promo)
admin.site.register(Order)
admin.site.register(OrderItem)
admin.site.register(Cart)
admin.site.register(Page)
admin.site.register(Menu)
admin.site.register(News)
admin.site.register(Career)
