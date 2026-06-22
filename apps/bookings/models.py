from django.db import models
from django.conf import settings
from apps.core.models import Service, ServiceProvider

class Booking(models.Model):
    """
    Model to track service bookings between a customer and a provider.
    """
    STATUS_CHOICES = [
        ('pending', 'Pending'),
        ('accepted', 'Accepted'),
        ('in_progress', 'In Progress'),
        ('completed', 'Completed'),
        ('cancelled', 'Cancelled'),
        ('rejected', 'Rejected'),
    ]

    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='bookings'
    )
    service = models.ForeignKey(
        Service,
        on_delete=models.CASCADE,
        related_name='bookings'
    )
    provider = models.ForeignKey(
        ServiceProvider,
        on_delete=models.CASCADE,
        related_name='bookings'
    )
    
    booking_date = models.DateField()
    booking_time = models.TimeField()
    
    # Financials (snapshot at time of booking)
    total_amount = models.DecimalField(max_digits=10, decimal_places=2)
    
    # Status & Tracking
    status = models.CharField(max_length=20, choices=STATUS_CHOICES, default='pending')
    notes = models.TextField(blank=True, help_text="Customer notes or special instructions")
    address = models.TextField(help_text="Service location address")
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    completed_at = models.DateTimeField(null=True, blank=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Booking #{self.id} - {self.service.title} ({self.status})"

    @property
    def can_accept(self):
        return self.status == 'pending'

    @property
    def can_cancel(self):
        return self.status in ['pending', 'accepted', 'in_progress']

