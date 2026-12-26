from django.urls import path

from . import views

urlpatterns = [
    path("places", views.places),
    path("plan", views.plan),
    path("corridor", views.corridor),
    path("health", views.health),
    path("health/services", views.health_services),
]
