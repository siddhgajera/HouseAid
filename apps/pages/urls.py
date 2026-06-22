from django.urls import path
from . import views

app_name = 'pages'

urlpatterns = [
    path('terms/', views.terms, name='terms'),
    path('privacy/', views.privacy, name='privacy'),
    path('about/', views.about, name='about'),
    path('how-it-works/', views.how_it_works, name='how_it_works'),
    path('become-provider/', views.become_provider, name='become_provider'),
]
