from django.urls import path

from . import views

app_name = 'wrapped'

urlpatterns = [
    path('', views.overview, name='overview'),
]
