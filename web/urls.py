# web/urls.py
from django.urls import path
from .views import index, lotes, movimentos

urlpatterns = [
    path('', index, name='home'),
    path('lotes/', lotes, name='lotes'),
]
