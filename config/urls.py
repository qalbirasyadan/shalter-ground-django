"""Root URL configuration for Shalter Ground."""
from django.conf import settings
from django.conf.urls.static import static
from django.contrib import admin
from django.urls import include, path

urlpatterns = [
    path('django-admin/', admin.site.urls),
    path('', include('store.urls')),
]

# Serve media/static assets directly (needed on Vercel demo where no separate web server is configured).
urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
urlpatterns += static('/storage/', document_root=settings.MEDIA_ROOT)
urlpatterns += static('/images/', document_root=settings.BASE_DIR / 'static' / 'images')
