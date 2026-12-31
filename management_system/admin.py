# admin.py
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import (
    User, ProfessionalProfile, CustomerProfile, Service,
    ProfessionalService, Appointment, ProfessionalBlockedTime, WorkTimeSlot
)
from .services import email_services


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Columnas que ves en el listado
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_staff')
    list_filter = BaseUserAdmin.list_filter + ('role',)
    readonly_fields = ('email_verified',)

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Rol', {'fields': ('role', 'email_verified')}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Rol', {'fields': ('role',)}),
    )

    def save_model(self, request, obj, form, change):
        old_email = None
        if change and obj.pk:
            old_email = User.objects.filter(pk=obj.pk).values_list('email', flat=True).first()
        email_changed = change and (
            (old_email or '').strip().casefold() != (obj.email or '').strip().casefold()
        )
        if email_changed:
            obj.email_verified = False
        super().save_model(request, obj, form, change)
        if email_changed:
            email_services.send_verification_email_safely(obj)

admin.site.register([
    ProfessionalProfile,
    CustomerProfile,
    Service,
    ProfessionalService,
    Appointment,
    ProfessionalBlockedTime,
    WorkTimeSlot,
])