from django.urls import path
from . import views

app_name = 'payments'

urlpatterns = [
    # Payment Processing
    path('checkout/<int:booking_id>/', views.checkout, name='checkout'),
    path('process/', views.process_payment, name='process'),
    path('success/', views.payment_success, name='success'),
    path('failed/', views.payment_failed, name='failed'),
    path('invoice/<int:booking_id>/', views.invoice, name='invoice'),
    path('wallet/', views.wallet, name='wallet'),
    path('api/wallet-data/', views.api_wallet_data, name='api_wallet_data'),
    path('api/add-money/', views.api_add_money, name='api_add_money'),
    path('api/withdraw-money/', views.api_withdraw_money, name='api_withdraw_money'),
]
