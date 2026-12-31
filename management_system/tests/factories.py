import factory
from factory.django import DjangoModelFactory
from management_system.models import (User, Service, Appointment, ProfessionalBlockedTime)
from django.utils import timezone
from datetime import time, timedelta
from factory import SubFactory

DEFAULT_PASSWORD = 'hesoyam2'

class UserFactory(DjangoModelFactory):
    class Meta:
        model = User
        
    username = factory.Sequence(lambda n: f"user{n}")
    email = factory.LazyAttribute(lambda o: f"{o.username}@example.com")
    password = DEFAULT_PASSWORD
    role = 'customer'
    email_verified = True
    
    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        user = cls._get_manager(model_class).create_user(*args, **kwargs)
        user.raw_password = DEFAULT_PASSWORD
        return user
    
class ProfessionalFactory(UserFactory):    
    role = 'professional'
    
class CustomerFactory(UserFactory):
    role = 'customer'
    
class AdminFactory(UserFactory):
  
    @classmethod
    def _create(cls, model_class, *args, **kwargs):
        return cls._get_manager(model_class).create_superuser(*args, **kwargs)
    
class ServiceFactory(DjangoModelFactory):
    class Meta:
        model = Service
    
    service_name = factory.Sequence(lambda n: f"service{n}")

class AppointmentFactory(DjangoModelFactory):
    class Meta:
        model = Appointment
        
    professional = SubFactory(ProfessionalFactory)
    customer = SubFactory(CustomerFactory)
    service = SubFactory(ServiceFactory)
    price = 1
    duration = timedelta(hours = 1)
    start_at = timezone.now() + timedelta(hours = 1)
    end_at = start_at + duration


class ProfessionalBlockedTimeFactory(DjangoModelFactory):
    class Meta:
        model = ProfessionalBlockedTime

    professional = SubFactory(ProfessionalFactory)
    date = factory.LazyFunction(lambda: timezone.localdate() + timedelta(days=7))
    start_time = time(10, 0)
    end_time = time(11, 0)
    