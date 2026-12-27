import pytest
from management_system.tests.factories import (
    ProfessionalFactory,
    CustomerFactory,
    AdminFactory,
    ServiceFactory,
    AppointmentFactory)
from management_system.models import (
    ProfessionalService,
    Appointment,
    ProfessionalBlockedTime,
    WorkTimeSlot,
)
from rest_framework.test import APIClient
from rest_framework_simplejwt.tokens import RefreshToken
from datetime import timedelta

def pytest_configure(config):
    config.addinivalue_line(
        "markers",
        "concurrency: tests que ejercitan condiciones de carrera)",
    )


@pytest.fixture
def professional(db):
    return ProfessionalFactory()

@pytest.fixture
def customer(db):
    return CustomerFactory()

@pytest.fixture
def admin(db):
    return AdminFactory()

@pytest.fixture
def admin_client(admin):
    client = APIClient()
    refresh = RefreshToken.for_user(admin)
    client.credentials(HTTP_AUTHORIZATION = f"Bearer {refresh.access_token}")
    return client 

@pytest.fixture
def customer_client(customer):
    client = APIClient()
    refresh = RefreshToken.for_user(customer)
    client.credentials(HTTP_AUTHORIZATION = f"Bearer {refresh.access_token}")
    return client 

@pytest.fixture
def professional_client(professional):
    client = APIClient()
    refresh = RefreshToken.for_user(professional)
    client.credentials(HTTP_AUTHORIZATION = f"Bearer {refresh.access_token}")
    return client 

@pytest.fixture
def api_client():
    return APIClient()


@pytest.fixture
def user_client_maker():
    def _make(user):
        client = APIClient()
        refresh = RefreshToken.for_user(user)
        client.credentials(HTTP_AUTHORIZATION = f"Bearer {refresh.access_token}")
        return client
    return _make

@pytest.fixture
def service():
    return ServiceFactory()

@pytest.fixture
def professionalservice(professional, service):
    default_price = 1
    default_duration = timedelta(hours=1)
    return ProfessionalService.objects.create(
        professional = professional,
        service = service,
        price = default_price,
        duration = default_duration,
        description = "default description")
    
@pytest.fixture
def professionalservice_maker():
    def _maker(professional, service, price, duration, description = None):
        return ProfessionalService.objects.create(
            professional = professional,
            service = service,
            price = price,
            duration = duration,
            description = description if description else 'default description')
    return _maker

@pytest.fixture
def appointment_maker():
    def _maker(professional, customer, service, start_at, price, duration, end_at):
        return Appointment.objects.create(
            professional = professional,
            customer = customer,
            service = service,
            start_at = start_at,
            price = price,
            duration = duration,
            end_at = end_at
        )
    return _maker

@pytest.fixture
def work_time_slot_maker():
    def _maker(professional, day, start_time, end_time):
        return WorkTimeSlot.objects.create(
            professional = professional,
            day = day,
            start_time = start_time,
            end_time = end_time,
        )
    return _maker

@pytest.fixture
def blocked_time_maker():
    def _maker(professional, date, start_time, end_time):
        return ProfessionalBlockedTime.objects.create(
            professional=professional,
            date=date,
            start_time=start_time,
            end_time=end_time,
        )
    return _maker


@pytest.fixture
def appointment():
    return AppointmentFactory()
        
    


        
            