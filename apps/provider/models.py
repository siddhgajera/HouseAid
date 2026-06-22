from django.db import models
from django.contrib.auth.models import User
from django.db.models.signals import post_save
from django.dispatch import receiver
from django.core.validators import MinValueValidator, MaxValueValidator


class ServiceProvider(models.Model):
    """Service Provider Model"""
    
    VERIFICATION_STATUS_CHOICES = [
        ('pending', 'Pending Verification'),
        ('approved', 'Approved'),
        ('rejected', 'Rejected'),
        ('suspended', 'Suspended'),
    ]
    
    PROVIDER_TYPE_CHOICES = [
        ('individual', 'Individual'),
        ('agency', 'Agency/Company'),
    ]
    
    AVAILABILITY_CHOICES = [
        ('available', 'Available'),
        ('busy', 'Busy'),
        ('offline', 'Offline'),
    ]
    
    # User Reference
    user = models.OneToOneField(User, on_delete=models.CASCADE, related_name='service_provider')
    
    # Basic Information
    provider_type = models.CharField(max_length=20, choices=PROVIDER_TYPE_CHOICES, default='individual')
    business_name = models.CharField(max_length=200, blank=True, null=True)
    phone = models.CharField(max_length=20)
    avatar = models.ImageField(upload_to='provider_avatars/', blank=True, null=True)
    
    # Address Information
    address = models.TextField()
    city = models.CharField(max_length=100)
    pincode = models.CharField(max_length=10)
    latitude = models.FloatField(blank=True, null=True)
    longitude = models.FloatField(blank=True, null=True)
    
    # Professional Information
    skills = models.JSONField(default=list, help_text="List of skills/specializations")
    skill_tags = models.CharField(max_length=500, blank=True, help_text="Comma-separated skills")
    years_of_experience = models.IntegerField(default=0, validators=[MinValueValidator(0)])
    hourly_rate = models.DecimalField(max_digits=10, decimal_places=2, default=0.00, validators=[MinValueValidator(0)])
    
    # Verification & KYC
    verification_status = models.CharField(max_length=20, choices=VERIFICATION_STATUS_CHOICES, default='pending')
    is_verified = models.BooleanField(default=False)
    verification_date = models.DateTimeField(blank=True, null=True)
    
    # Government ID Documents
    aadhar_number = models.CharField(max_length=12, blank=True, null=True, unique=True)
    aadhar_verified = models.BooleanField(default=False)
    
    pan_number = models.CharField(max_length=10, blank=True, null=True, unique=True)
    pan_verified = models.BooleanField(default=False)
    
    # Bank Details for Payments
    bank_account_holder = models.CharField(max_length=200, blank=True, null=True)
    bank_account_number = models.CharField(max_length=20, blank=True, null=True)
    bank_ifsc_code = models.CharField(max_length=11, blank=True, null=True)
    bank_verified = models.BooleanField(default=False)
    
    # Profile Details
    bio = models.TextField(blank=True, null=True)
    availability_status = models.CharField(max_length=20, choices=AVAILABILITY_CHOICES, default='offline')
    
    # Ratings & Reviews
    average_rating = models.FloatField(default=0.0, validators=[MinValueValidator(0), MaxValueValidator(5)])
    total_reviews = models.IntegerField(default=0)
    total_bookings = models.IntegerField(default=0)
    completed_bookings = models.IntegerField(default=0)
    
    # Financial Info
    total_earnings = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    wallet_balance = models.DecimalField(max_digits=12, decimal_places=2, default=0.00)
    
    # Account Status
    is_active = models.BooleanField(default=True)
    is_blocked = models.BooleanField(default=False)
    
    # Dates
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
        verbose_name_plural = "Service Providers"
    
    def __str__(self):
        return f"{self.business_name or self.user.first_name} - {self.get_provider_type_display()}"
    
    def get_completion_rate(self):
        """Calculate booking completion rate"""
        if self.total_bookings == 0:
            return 0
        return (self.completed_bookings / self.total_bookings) * 100


class ProviderDocument(models.Model):
    """Document storage for KYC verification"""
    
    DOCUMENT_TYPES = [
        ('aadhar', 'Aadhar Card'),
        ('pan', 'PAN Card'),
        ('selfie', 'Live Selfie'),
        ('license', 'License/Certificate'),
        ('bank_statement', 'Bank Statement'),
        ('insurance', 'Insurance Document'),
        ('other', 'Other'),
    ]
    
    provider = models.ForeignKey(ServiceProvider, on_delete=models.CASCADE, related_name='documents')
    document_type = models.CharField(max_length=20, choices=DOCUMENT_TYPES)
    document_file = models.FileField(upload_to='provider_documents/')
    document_number = models.CharField(max_length=100, blank=True)
    is_verified = models.BooleanField(default=False)
    upload_date = models.DateTimeField(auto_now_add=True)
    
    class Meta:
        ordering = ['-upload_date']
    
    def __str__(self):
        return f"{self.provider.user.username} - {self.get_document_type_display()}"


class ProviderSchedule(models.Model):
    """Availability Schedule for Service Providers"""
    
    DAYS_CHOICES = [
        (0, 'Monday'),
        (1, 'Tuesday'),
        (2, 'Wednesday'),
        (3, 'Thursday'),
        (4, 'Friday'),
        (5, 'Saturday'),
        (6, 'Sunday'),
    ]
    
    provider = models.ForeignKey(ServiceProvider, on_delete=models.CASCADE, related_name='schedules')
    day = models.IntegerField(choices=DAYS_CHOICES)
    start_time = models.TimeField()
    end_time = models.TimeField()
    is_available = models.BooleanField(default=True)
    
    class Meta:
        unique_together = ('provider', 'day')
        ordering = ['day']
    
    def __str__(self):
        return f"{self.provider.user.username} - {self.get_day_display()}"


class ProviderService(models.Model):
    """Services offered by provider with custom pricing"""
    
    provider = models.ForeignKey(ServiceProvider, on_delete=models.CASCADE, related_name='services')
    service_name = models.CharField(max_length=200)
    description = models.TextField()
    category = models.CharField(max_length=100)
    price = models.DecimalField(max_digits=10, decimal_places=2, validators=[MinValueValidator(0)])
    duration = models.IntegerField(help_text="Duration in minutes")
    is_active = models.BooleanField(default=True)
    
    created_at = models.DateTimeField(auto_now_add=True)
    updated_at = models.DateTimeField(auto_now=True)
    
    class Meta:
        ordering = ['-created_at']
    
    def __str__(self):
        return f"{self.provider.user.username} - {self.service_name}"


# Signal to create ServiceProvider profile when User is created with provider type
@receiver(post_save, sender=User)
def create_or_update_service_provider(sender, instance, created, **kwargs):
    """Auto-create service provider profile if needed"""
    # Only create if explicitly marked as provider (handled in registration)
    pass
