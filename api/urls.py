from django.urls import path
from . import views

urlpatterns = [
    path('route/', views.route_api, name='route_api'),
    path('stations/sample/', views.sample_stations, name='sample_stations'),
]
