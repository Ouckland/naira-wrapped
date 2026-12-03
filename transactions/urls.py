from django.urls import path

from . import views

app_name = 'transactions'

urlpatterns = [
    path('<int:pk>/edit/', views.update_transaction, name='update'),
]
