"""
Core/Services Models - Service catalog and categories
"""
from django.db import models
from django.conf import settings
from decimal import Decimal


class Category(models.Model):
    """Service category model"""
    name = models.CharField(max_length=100)
    slug = models.SlugField(unique=True)
    icon = models.CharField(max_length=50, default='fas fa-tools')
    description = models.TextField(blank=True)
    is_active = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        verbose_name_plural = 'Categories'
        ordering = ['name']
    
    def __str__(self):
        return self.name
    
    @property
    def service_count(self):
        return self.services.filter(is_active=True).count()


class ServiceProvider(models.Model):
    """Service provider profile"""
    user = models.OneToOneField(
        settings.AUTH_USER_MODEL, 
        on_delete=models.CASCADE,
        related_name='provider_profile'
    )
    business_name = models.CharField(max_length=200)
    description = models.TextField(blank=True)
    avatar = models.ImageField(upload_to='providers/', blank=True, null=True)
    phone = models.CharField(max_length=20)
    address = models.TextField(blank=True)
    is_verified = models.BooleanField(default=False)
    rating = models.DecimalField(max_digits=3, decimal_places=2, default=0.00)
    review_count = models.PositiveIntegerField(default=0)
    completed_jobs = models.PositiveIntegerField(default=0)
    
    # Skills & Availability
    skill_tags = models.CharField(max_length=500, blank=True, help_text="Comma-separated skill tags")
    working_hours = models.JSONField(default=dict, blank=True, help_text="Weekly availability schedule")
    
    is_available = models.BooleanField(default=True)
    created_at = models.DateTimeField(auto_now_add=True)
    
    def __str__(self):
        return self.business_name
    
    def get_full_name(self):
        return self.business_name or self.user.get_full_name()


class Service(models.Model):
    """Service listing model"""
    title = models.CharField(max_length=200)
    slug = models.SlugField(unique=True)
    description = models.TextField()
    category = models.ForeignKey(
        Category, 
        on_delete=models.CASCADE,
        related_name='services'
    )
    provider = models.ForeignKey(
        ServiceProvider,
        on_delete=models.CASCADE,
        related_name='services'
    )
    
    # Pricing
    base_price = models.DecimalField(max_digits=10, decimal_places=2)
    visit_fee = models.DecimalField(max_digits=10, decimal_places=2, default=0.00)
    tax_percentage = models.DecimalField(max_digits=5, decimal_places=2, default=5.00)
    
    # Details
    duration_minutes = models.PositiveIntegerField(default=60)
    image = models.ImageField(upload_to='services/', blank=True, null=True)
    
    # Status
    is_active = models.BooleanField(default=True)
    is_available = models.BooleanField(default=True)
    
    # Ratings
    average_rating = models.DecimalField(max_digits=3, decimal_places=2, default=0.00)
    review_count = models.PositiveIntegerField(default=0)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
    
    def __str__(self):
        return self.title
    
    @property
    def subtotal(self):
        """Base price + visit fee"""
        return self.base_price + self.visit_fee
    
    @property
    def tax_amount(self):
        """Calculate tax amount"""
        return (self.subtotal * self.tax_percentage) / Decimal('100')
    
    @property
    def total_price(self):
        """Total price including tax"""
        return self.subtotal + self.tax_amount


class ProviderDocument(models.Model):
    """
    Documents uploaded by providers for KYC verification.
    """
    DOCUMENT_TYPES = [
        ('id_proof', 'ID Proof (Aadhar/PAN)'),
        ('certification', 'Professional Certification'),
        ('insurance', 'Insurance Document'),
        ('other', 'Other'),
    ]

    provider = models.ForeignKey(
        ServiceProvider, 
        on_delete=models.CASCADE, 
        related_name='documents'
    )
    document_type = models.CharField(max_length=50, choices=DOCUMENT_TYPES)
    file = models.FileField(upload_to='provider_docs/')
    is_verified = models.BooleanField(default=False)
    created_at = models.DateTimeField(auto_now_add=True)

    def __str__(self):
        return f"{self.provider.business_name} - {self.get_document_type_display()}"


class Review(models.Model):
    """Ratings and reviews for service providers"""
    provider = models.ForeignKey(
        ServiceProvider,
        on_delete=models.CASCADE,
        related_name='reviews'
    )
    customer = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name='provider_reviews'
    )
    booking = models.OneToOneField(
        'bookings.Booking',
        on_delete=models.CASCADE,
        related_name='review'
    )
    rating = models.PositiveIntegerField(choices=[(i, i) for i in range(1, 6)])
    comment = models.TextField(blank=True)
    created_at = models.DateTimeField(auto_now_add=True)

    class Meta:
        ordering = ['-created_at']

    def __str__(self):
        return f"Review for {self.provider.business_name} by {self.customer.username}"

