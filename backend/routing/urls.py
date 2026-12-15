from django.urls import path
from .views import health, geocode_view, routes_view
urlpatterns = [
    path("health", health),
    path("geocode", geocode_view),
    path("routes", routes_view),
]
