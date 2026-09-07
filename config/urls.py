from django.contrib import admin
from django.urls import path, include
from django.conf import settings
from django.conf.urls.static import static

from ninja import NinjaAPI
from expenses.api import router as expenses_router

api = NinjaAPI(title="EFINTEL ERP API", version="1.0.0")
api.add_router("/", expenses_router)

urlpatterns = [
    path('admin/', admin.site.urls),
    path('api/v1/', api.urls),
    path('', include('expenses.urls')),
    path('remuneraciones/', include('payroll.urls')),
    path('compras/', include('procurement.urls')),
    path('talento/', include('talent.urls')),
]

if settings.DEBUG:
    urlpatterns += static(settings.MEDIA_URL, document_root=settings.MEDIA_ROOT)
