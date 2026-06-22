from django.db import models
from django.conf import settings


class WalletTransaction(models.Model):
    TYPE_CHOICES = [
        ('added_money', 'Added Money'),
        ('withdrawal', 'Withdrawal'),
        ('service_payment', 'Service Payment'),
        ('refund', 'Refund'),
    ]

    user = models.ForeignKey(settings.AUTH_USER_MODEL, on_delete=models.CASCADE, related_name='wallet_transactions')
    tx_type = models.CharField(max_length=30, choices=TYPE_CHOICES)
    title = models.CharField(max_length=255)
    amount = models.DecimalField(max_digits=12, decimal_places=2)
    is_credit = models.BooleanField(default=False)
    ref_id = models.CharField(max_length=64, blank=True, default='')
    method = models.CharField(max_length=64, blank=True, default='')
    metadata = models.JSONField(default=dict, blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        sign = '+' if self.is_credit else '-'
        return f"{self.user.username} {sign}{self.amount} ({self.tx_type})"
