from django.urls import path

from . import views

app_name = 'statements'

urlpatterns = [
    path('upload/', views.upload_statement, name='upload'),
    path('<uuid:pk>/unravel/', views.unravel_statement, name='unravel'),
    path('<uuid:pk>/', views.statement_detail, name='detail'),
    path('<uuid:pk>/process/', views.process_statement, name='process'),
    path('<uuid:pk>/confirm/', views.confirm_statement, name='confirm'),
    path('<uuid:pk>/delete/', views.delete_statement, name='delete'),
]
