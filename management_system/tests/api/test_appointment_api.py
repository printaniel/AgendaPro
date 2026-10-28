import pytest
from django.urls import reverse
from datetime import timedelta, datetime
from management_system.models import Appointment
from management_system.tests.factories import ProfessionalFactory, CustomerFactory, AppointmentFactory
from management_system.api.command_builders import build_create_appointment_command
from management_system.services.appointments_services import AppointmentService
from management_system.domain.exceptions import AppointmentConflict
from django.utils import timezone
import threading
from concurrent.futures import ThreadPoolExecutor
from django.db import OperationalError, connection, IntegrityError
from django.utils.dateparse import parse_datetime


@pytest.mark.django_db
class TestAppointmentCreateView:
    
    @pytest.fixture(autouse= True)
    def setup(self, professionalservice, customer, professional, service):
        self.correct_data = {
            "professional": professional.id,
            "customer": customer.id,
            "service": service.id,
            "start_at":datetime.now() + timedelta(days = 1),
            "end_at": datetime.now() + timedelta(days = 1) + timedelta(hours = 1),
            "duration": timedelta(hours = 1),
            "price": 1
            }
        self.url = reverse('appointment_create')
    
    def test_not_authenticated_user_cannot_access(self, api_client):
        response = api_client.post(self.url)
        assert response.status_code == 401
    
    def test_create_with_past_date_not_allowed(self, customer_client):
        past_date = datetime.now() - timedelta(days = 1)
        self.correct_data['start_at'] = past_date
        data_with_past_date = self.correct_data.copy()
        
        response = customer_client.post(self.url, data = data_with_past_date)
                
        assert response.status_code == 400
        assert 'start_at' in response.data
        
    
    def test_customer_doesnt_send_professional(self, customer_client):
        self.correct_data.pop('professional')
        data_without_professional = self.correct_data
        
        response = customer_client.post(self.url, data = data_without_professional)
        assert response.status_code == 400
        assert 'professional' in response.data
        
    
    def test_professional_doesnt_send_customer(self, professional_client):
        self.correct_data.pop('customer')
        data_without_customer = self.correct_data
    
        response = professional_client.post(self.url, data = data_without_customer)
        assert response.status_code == 400
        assert 'customer' in response.data
    
    def test_non_existing_service(self, customer_client):
        self.correct_data['service'] = 99999999
        data_with_non_existing_service = self.correct_data.copy()
        
        response = customer_client.post(self.url, data = data_with_non_existing_service)

        assert response.status_code == 400
        assert 'service' in response.data

    def test_professional_already_have_this_date_ocupated(self,appointment_maker, professional, customer, service, customer_client ):
        tomorrow_date = timezone.now() + timedelta(days = 1)
        appointment = appointment_maker(
            professional,
            customer,
            service,
            start_at = tomorrow_date, 
            end_at = tomorrow_date + timedelta(hours = 1),
            price = 1,
            duration = timedelta(hours = 1))
        appointment.save()
        self.correct_data['start_at'] = tomorrow_date
        
        response = customer_client.post(self.url, data = self.correct_data)
        
        assert response.status_code == 409
    
    def test_professional_doesnt_have_service(self, customer_client):
        another_professional = ProfessionalFactory()
        self.correct_data['professional'] = another_professional.id
        response = customer_client.post(self.url, data = self.correct_data)
        
        assert response.status_code == 400
        assert response.data['error']['code'] == 'service_not_offered'
   

@pytest.mark.concurrency
@pytest.mark.django_db(transaction=True)
def test_two_simultaneous_bookings_only_one_wins(
    service, professional, professionalservice,
):
    """
    Dos clientes intentan reservar el mismo slot exactamente a la vez.
    Debe ganar uno y solo uno.

    En SQLite no existe ExclusionConstraint, así que el conflicto lo
    detecta el servicio (AppointmentConflict) tras haber tomado el
    write lock con un UPDATE. Nunca es un IntegrityError.
    """
    customer_a = CustomerFactory()
    customer_b = CustomerFactory()

    barrier = threading.Barrier(2, timeout=30)
    start = timezone.now() + timedelta(days=1)

    def book(customer):
        """Worker: un intento de reserva en su propio hilo."""
        try:
            cmd = build_create_appointment_command(
                customer, 
                validated_data = {
                "customer":customer,
                "professional":professional,
                "service":service,
                "start_at":start
                }
            )
            barrier.wait() 
            AppointmentService.create_appointment(cmd=cmd)
            return "ok"
        except AppointmentConflict:
            return "conflict" 
        except OperationalError as exc:
            if "locked" in str(exc).lower():
                return "locked"     
            raise
        except IntegrityError:
            raise
        finally:
            connection.close() 

    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(book, [customer_a, customer_b]))

    # ── Aserciones de la carrera ─────────────────────────────────────
    assert results.count("ok") == 1, (
        f"Debe ganar exactamente uno. Resultados: {results}"
    )
    assert results.count("conflict") + results.count("locked") == 1, (
        f"Debe perder exactamente uno. Resultados: {results}"
    )

    # ── Aserción de persistencia ─────────────────────────────────────
    persisted = Appointment.objects.filter(
        professional=professional,
        status=Appointment.Status.CONFIRMED,
    )
    assert persisted.count() == 1, (
        f"Debe existir exactamente UNA cita confirmada. "
        f"Encontradas: {persisted.count()}"
    )

    # ── Aserción del snapshot (camino ganador) ───────────────────────
    winner = persisted.get()
    assert winner.start_at == start
    assert winner.duration == professionalservice.duration
    assert winner.price == professionalservice.price
    assert winner.end_at == start + professionalservice.duration

@pytest.mark.django_db       
class TestAppointmentListView:
    
    @pytest.fixture(autouse = True)
    def setup(self):
        self.url = reverse('appointment_list')
        
    def test_admin_can_access(self, admin_client):
        
        appointment0 = AppointmentFactory()
        appointment1 = AppointmentFactory()
        
        response = admin_client.get(self.url)
        
        assert response.status_code == 200
        assert len(response.data) == 2
        assert parse_datetime(response.data[0]['start_at']) == appointment0.start_at
        
    
    def test_professional_cannot_access(self, professional_client):
        response = professional_client.get(self.url)
        
        assert response.status_code == 403
    
    def test_customer_cannot_access(self, customer_client):
        response = customer_client.get(self.url)
        
        assert response.status_code == 403
    
    def test_not_authenticated_user_cannot_access(self, api_client):
        response = api_client.get(self.url)
        
        assert response.status_code == 401
    
@pytest.mark.django_db
class TestAppointmentRetrieveView:
    
    @pytest.fixture(autouse= True)
    def setup(self, appointment):
        self.appointment = appointment
        self.url = reverse('appointment_retrieve', args=[appointment.id])
    
    def test_admin_can_access(self, admin_client):
        response = admin_client.get(self.url)
        
        assert response.status_code == 200
        assert response.data['professional_name'] == self.appointment.professional.username
        assert response.data['customer_name'] == self.appointment.customer.username
        assert parse_datetime(response.data['start_at']) ==  self.appointment.start_at
    
    def test_professional_owner_can_access(self, user_client_maker):
        profesional_client = user_client_maker(self.appointment.professional)
        response = profesional_client.get(self.url)
        
        assert response.status_code == 200
        assert response.data['professional_name'] == self.appointment.professional.username
        assert response.data['customer_name'] == self.appointment.customer.username
        assert parse_datetime(response.data['start_at']) ==  self.appointment.start_at
    
    def test_customer_owner_can_access(self, user_client_maker):
        customer_client = user_client_maker(self.appointment.customer)
        response = customer_client.get(self.url)
        
        assert response.status_code == 200
        assert response.data['professional_name'] == self.appointment.professional.username
        assert response.data['customer_name'] == self.appointment.customer.username
        assert parse_datetime(response.data['start_at']) ==  self.appointment.start_at
    
    def test_another_professional_cannot_access(self, user_client_maker):
        another_professional_client = user_client_maker(ProfessionalFactory())
        response = another_professional_client.get(self.url)
        
        assert response.status_code == 403
    
    def test_another_customer_cannot_access(self, user_client_maker):
        another_customer_client = user_client_maker(CustomerFactory())
        response = another_customer_client.get(self.url)
        
        assert response.status_code == 403    
        
    def test_non_authenticated_user_cannot_access(self, api_client):
        response = api_client.get(self.url)
        
        assert response.status_code == 401
    
    
@pytest.mark.django_db
class TestAppointmentUpdateView:
    
    @pytest.fixture(autouse= True)
    def setup(self, appointment):
        self.appointment = appointment
        self.correct_start_at = timezone.now() + timedelta(hours = 1)
        self.url = reverse('appointment_update', args = [appointment.id])
    
    def test_admin_can_access(self, admin_client):        
        response = admin_client.patch(self.url, data = {"start_at":self.correct_start_at})   
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.start_at == self.correct_start_at
    
    def test_professional_owner_can_access(self, user_client_maker):
        profesional_client = user_client_maker(self.appointment.professional)
        response = profesional_client.patch(self.url, data = {"start_at":self.correct_start_at})
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.start_at == self.correct_start_at
    
    def test_customer_owner_can_access(self, user_client_maker):
        customer_client = user_client_maker(self.appointment.customer)
        response = customer_client.patch(self.url, data = {"start_at":self.correct_start_at})
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.start_at == self.correct_start_at
            
    def test_another_professional_cannot_access(self, user_client_maker):
        another_professional_client = user_client_maker(ProfessionalFactory())
        response = another_professional_client.patch(self.url)
        
        assert response.status_code == 403
    
    def test_another_customer_cannot_access(self, user_client_maker):
        another_customer_client = user_client_maker(CustomerFactory())
        response = another_customer_client.patch(self.url)
        
        assert response.status_code == 403    
        
    def test_non_authenticated_user_cannot_access(self, api_client):
        response = api_client.patch(self.url)
        
        assert response.status_code == 401
            

@pytest.mark.django_db
class TestAppointmentCancelView:
    
    @pytest.fixture(autouse= True)
    def setup(self, appointment):
        self.appointment = appointment
        self.url = reverse('appointment_cancel', args = [appointment.id])
    
    def test_admin_can_access(self, admin_client):        
        response = admin_client.patch(self.url)   
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.cancelled_at != None
    
    def test_professional_owner_can_access(self, user_client_maker):
        profesional_client = user_client_maker(self.appointment.professional)
        response = profesional_client.patch(self.url)   
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.cancelled_at != None
    
    def test_customer_owner_can_access(self, user_client_maker):
        customer_client = user_client_maker(self.appointment.customer)
        response = customer_client.patch(self.url)   
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.cancelled_at != None
            
    def test_another_professional_cannot_access(self, user_client_maker):
        another_professional_client = user_client_maker(ProfessionalFactory())
        response = another_professional_client.patch(self.url)
        
        assert response.status_code == 403
    
    def test_another_customer_cannot_access(self, user_client_maker):
        another_customer_client = user_client_maker(CustomerFactory())
        response = another_customer_client.patch(self.url)
        
        assert response.status_code == 403    
        
    def test_non_authenticated_user_cannot_access(self, api_client):
        response = api_client.patch(self.url)
        
        assert response.status_code == 401