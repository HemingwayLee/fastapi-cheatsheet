from django.urls import path

from bench import views

urlpatterns = [
    path("", views.root),
    path("api/info", views.info),
    path("api/io", views.io_bound),
    path("api/cpu", views.cpu_bound),
]
