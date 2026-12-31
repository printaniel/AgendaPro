from django.contrib.postgres.constraints import ExclusionConstraint
from django.contrib.postgres.fields import DateTimeRangeField, RangeOperators
from django.db import models
from django.contrib.auth.models import AbstractUser, UserManager as DjangoUserManager
from django.db.models import F, Func, Q, Value
from django.db.models.expressions import ExpressionWrapper
from django.db.models.functions import Lower


class UserQuerySet(models.QuerySet):
    
    def customers(self):
        return self.filter(role = 'customer')
    
    def professionals(self):
        return self.filter(role = 'professional')

    def active_customers(self):
        return self.filter(role = 'customer', is_active = True)
    
    def active_professionals(self):
        return self.filter(role = 'professional', is_active = True)
    
    def get_active_user(self, pk: int):
        return self.get(is_active = True, id = pk)

class UserManager(DjangoUserManager.from_queryset(UserQuerySet)):
    pass

class User(AbstractUser):
    class Role(models.TextChoices):
        PROFESSIONAL = 'professional', 'Professional'
        CUSTOMER = 'customer', 'Customer'
    role = models.CharField(max_length = 50,choices = Role.choices)
    email_verified = models.BooleanField(default=False)
    objects = UserManager()

    class Meta(AbstractUser.Meta):
        constraints = [
            models.UniqueConstraint(
                Lower("email"),
                "role",
                condition=~Q(email=""),
                name="unique_email_per_role",
            ),
        ]
    
    def __str__(self):
        return self.username
    
    def deactivate(self):
        self.is_active = False
        self.save(update_fields=["is_active"])
    
class ProfessionalProfile(models.Model):
    user = models.OneToOneField(User, on_delete= models.CASCADE)
    bio = models.CharField(max_length= 300)
   
    def __str__(self):
        return f"{self.user.username} - Profile"
        
class CustomerProfile(models.Model):
    user = models.OneToOneField(User, on_delete= models.CASCADE)
    
    def __str__(self):
        return f"{self.user.username} - Profile"
    
class Service(models.Model):
    service_name = models.CharField(max_length = 50)
    professional = models.ManyToManyField(User, through = 'ProfessionalService', related_name = 'services')

    def __str__(self):
        return self.service_name
    
class ProfessionalService(models.Model): 
    professional = models.ForeignKey(User, on_delete = models.PROTECT, related_name = 'professional_services')
    service = models.ForeignKey(Service, on_delete = models.PROTECT)
    price = models.DecimalField(max_digits = 10, decimal_places = 2)
    duration = models.DurationField()
    description = models.TextField(blank = True, null = True)

    class Meta:
        unique_together = ['professional', 'service']

    def __str__(self):
        return f"{self.professional.username} - {self.service.service_name}"

class Appointment(models.Model):
    class Status(models.TextChoices):
        CONFIRMED = "confirmed", "Confirmed"
        CANCELLED = "cancelled", "Cancelled"
        LATE_CANCELLED = "late_cancelled", "Late cancelled"
        COMPLETED = "completed", "Completed"
        NO_SHOW = "no_show", "No show"

    customer = models.ForeignKey(User, on_delete = models.PROTECT, related_name = 'appointments_as_customer')
    professional = models.ForeignKey(User, on_delete = models.PROTECT, related_name = 'appointments_as_professional')
    service = models.ForeignKey(Service, on_delete = models.PROTECT)
    start_at = models.DateTimeField()
    
    end_at       = models.DateTimeField()
    duration     = models.DurationField()
    price        = models.DecimalField(max_digits = 10, decimal_places = 2)
    cancelled_at = models.DateField(null = True, blank = True) 
    create_at    = models.DateTimeField(auto_now_add = True)
    
    
    status = models.CharField(max_length=20, choices=Status.choices, default=Status.CONFIRMED)
   
    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_at__gt=models.F("start_at")),
                name="appointment_end_after_start",
            ),
            ExclusionConstraint(
                name="exclude_overlapping_confirmed_appointments",
                expressions=[
                    ("professional", RangeOperators.EQUAL),
                    (
                        Func(
                            F("start_at"),
                            F("end_at"),
                            Value("[)", output_field=models.CharField()),
                            function="tstzrange",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
                condition=models.Q(status="confirmed"),
            ),
        ]
        indexes = [
            models.Index(fields=["professional", "status", "start_at", "end_at"]),
        ]
        
    def transaction_to(self, new_status):
        if new_status in Appointment.Status:
            self.status = new_status
            self.save(update_fields=["status"])
            
        
    def __str__(self):
        return f"Appointment: {self.customer.username} - {self.professional.username} - {self.service.service_name} - {self.start_at}"



class DayOfWeek(models.TextChoices):
    MONDAY    = "monday",    "Monday"
    TUESDAY   = "tuesday",   "Tuesday"
    WEDNESDAY = "wednesday", "Wednesday"
    THURSDAY  = "thursday",  "Thursday"
    FRIDAY    = "friday",    "Friday"
    SATURDAY  = "saturday",  "Saturday"
    SUNDAY    = "sunday",    "Sunday"


class WorkTimeSlot(models.Model):
    professional = models.ForeignKey(
        "User",
        related_name="work_time_slots",
        on_delete=models.CASCADE,
    )
    day        = models.CharField(max_length=9, choices=DayOfWeek.choices)
    start_time = models.TimeField()
    end_time   = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="worktimeslot_end_after_start",
            ),
        ]
    
    def __str__(self):
        return f"{self.professional.username} - {self.day} - {self.start_time} to {self.end_time}"


class ProfessionalBlockedTime(models.Model):
    professional = models.ForeignKey(
        "User",
        related_name="blocked_times",
        on_delete=models.CASCADE,
    )
    date = models.DateField()
    start_time = models.TimeField()
    end_time = models.TimeField()

    class Meta:
        constraints = [
            models.CheckConstraint(
                condition=models.Q(end_time__gt=models.F("start_time")),
                name="professionalblockedtime_end_after_start",
            ),
            ExclusionConstraint(
                name="exclude_overlapping_professional_blocked_times",
                expressions=[
                    ("professional", RangeOperators.EQUAL),
                    ("date", RangeOperators.EQUAL),
                    (
                        Func(
                            ExpressionWrapper(
                                F("date") + F("start_time"),
                                output_field=models.DateTimeField(),
                            ),
                            ExpressionWrapper(
                                F("date") + F("end_time"),
                                output_field=models.DateTimeField(),
                            ),
                            Value("[)", output_field=models.CharField()),
                            function="tsrange",
                            output_field=DateTimeRangeField(),
                        ),
                        RangeOperators.OVERLAPS,
                    ),
                ],
            ),
        ]

    def __str__(self):
        return (
            f"{self.professional.username} - {self.date} "
            f"{self.start_time} to {self.end_time}"
        )