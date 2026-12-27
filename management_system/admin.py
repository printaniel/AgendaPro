# admin.py
from django.contrib import admin
from django.contrib.auth.admin import UserAdmin as BaseUserAdmin
from .models import (
    User, ProfessionalProfile, CustomerProfile, Service,
    ProfessionalService, Appointment, ProfessionalBlockedTime, WorkTimeSlot
)


@admin.register(User)
class UserAdmin(BaseUserAdmin):
    # Columnas que ves en el listado
    list_display = ('username', 'email', 'first_name', 'last_name', 'role', 'is_staff')
    list_filter = BaseUserAdmin.list_filter + ('role',)

    fieldsets = BaseUserAdmin.fieldsets + (
        ('Rol', {'fields': ('role',)}),
    )
    add_fieldsets = BaseUserAdmin.add_fieldsets + (
        ('Rol', {'fields': ('role',)}),
    )

admin.site.register([
    ProfessionalProfile,
    CustomerProfile,
    Service,
    ProfessionalService,
    Appointment,
    ProfessionalBlockedTime,
    WorkTimeSlot,
])