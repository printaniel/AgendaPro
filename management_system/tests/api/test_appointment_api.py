import pytest
from django.urls import reverse
from datetime import timedelta, datetime, time
from management_system.models import Appointment, ProfessionalService, WorkTimeSlot
from management_system.tests.factories import ProfessionalFactory, CustomerFactory, AppointmentFactory, ServiceFactory
from management_system.api.command_builders import build_create_appointment_command
from management_system.services.appointments_services import AppointmentService
from management_system.domain.exceptions import AppointmentConflict
from django.utils import timezone
import threading
from concurrent.futures import ThreadPoolExecutor
from django.db import OperationalError, connection, IntegrityError
from django.utils.dateparse import parse_datetime


WEEKDAYS = [
    "monday",
    "tuesday",
    "wednesday",
    "thursday",
    "friday",
    "saturday",
    "sunday",
]


def future_midday(days_ahead: int = 1, hour: int = 10):
    return (timezone.localtime() + timedelta(days=days_ahead)).replace(
        hour=hour, minute=0, second=0, microsecond=0
    )


def full_workday(professional, moment, start_hour: int = 9, end_hour: int = 17):
    local = timezone.localtime(moment)
    return WorkTimeSlot.objects.create(
        professional=professional,
        day=WEEKDAYS[local.weekday()],
        start_time=time(start_hour, 0),
        end_time=time(end_hour, 0),
    )


@pytest.mark.django_db
class TestAppointmentCreateView:
    
    @pytest.fixture(autouse= True)
    def setup(self, professionalservice, customer, professional, service):
        self.correct_data = {
            "professional": professional.id,
            "customer": customer.id,
            "service": service.id,
            "start_at":datetime.now() + timedelta(days = 1)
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
    def test_two_simultaneous_bookings_only_one_wins(self,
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
        start = future_midday(hour=10)
        full_workday(professional, start)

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
        
    def test_create_parcial_overlappint_appointments_are_rejected(self, customer):
        #Arrange
        appointment0 = AppointmentFactory() # Comienza en una hora y termina en dos horas (duracion del servicio 1h )
        ProfessionalService.objects.create(
            professional = appointment0.professional,
            service = appointment0.service,
            price = 1,
            duration = timedelta(hours = 1),
            )
        
        command = build_create_appointment_command(
                  customer,
                  {"professional": appointment0.professional,
                  "customer": customer, 
                  "service": appointment0.service,
                  "start_at": timezone.now() + timedelta( hours = 1.5)}) # Comienza en una hora y media (se solapan parcialmente)
        #Act
        #Assert
        with pytest.raises(AppointmentConflict):
            AppointmentService.create_appointment(command)
            
    
    def test_create_total_overlappint_appointments_are_retejected(self, customer):
        #Arrange
        appointment0 = AppointmentFactory() # Comienza en una hora y termina en dos horas (duracion del servicio 1h)
        another_service = ServiceFactory()
        ProfessionalService.objects.create(
            professional = appointment0.professional,
            service = appointment0.service,
            price = 1,
            duration = timedelta(hours = 1),
            )
        
        ProfessionalService.objects.create(
                professional = appointment0.professional,
                service = another_service,
                price = 1,
                duration = timedelta(minutes = 25),
                )
        
        command = build_create_appointment_command(
                  customer,
                  {"professional": appointment0.professional,
                  "customer": customer, 
                  "service": appointment0.service,
                  "start_at": timezone.now() + timedelta( hours = 1.5)}) # Comienza cuando la otra cita esta a la mitad y termina antes
        #Act
        #Assert
        with pytest.raises(AppointmentConflict):
            AppointmentService.create_appointment(command)
    
    def test_create_consecutive_appointments_are_accepted(self, customer):
        #Arrange
        safe_start = future_midday(hour=10)
        appointment0 = AppointmentFactory(start_at=safe_start, end_at=safe_start + timedelta(hours=1)) # Comienza a las 10 y termina a las 11 (duracion del servicio 1h)
        full_workday(appointment0.professional, safe_start)
        ProfessionalService.objects.create(
            professional = appointment0.professional,
            service = appointment0.service,
            price = 1,
            duration = timedelta(hours = 1),
            )
        
        start_when_last_finish = appointment0.end_at
        command = build_create_appointment_command(
                  customer,
                  {"professional": appointment0.professional,
                  "customer": customer, 
                  "service": appointment0.service,
                  "start_at": start_when_last_finish}) # Comienza cuando la otra termina(citas consecutivas)
        
        # Act
        appointment = AppointmentService.create_appointment(command) 
        # Assert
        assert appointment.start_at == appointment0.end_at
        assert appointment.professional == appointment0.professional
        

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
    def setup(self, appointment, work_time_slot_maker):
        self.appointment = appointment
        seed_start = future_midday(hour=10)
        self.appointment.start_at = seed_start
        self.appointment.end_at = seed_start + self.appointment.duration
        self.appointment.save()
        local = timezone.localtime(seed_start)
        work_time_slot_maker(
            self.appointment.professional,
            WEEKDAYS[local.weekday()],
            time(9, 0),
            time(17, 0),
        )
        self.correct_start_at = seed_start.replace(hour=11)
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
        
    def test_update_that_provocate_parcial_overlappint_appointments_are_rejected(self, customer, service):
        # Arrange
        base = future_midday(hour=10)
        appointment0 = AppointmentFactory(start_at=base, end_at=base + timedelta(hours=1))
        appointment1 = AppointmentFactory()
        full_workday(appointment0.professional, base)
        
        appointment1.professional = appointment0.professional
        appointment1.start_at = base + timedelta(hours = 4) # Comienza mucho despues de la cita anterior, evitando que se solapen
        appointment1.end_at = appointment1.start_at + appointment1.duration
        appointment1.save()
        
        ProfessionalService.objects.create(professional = appointment0.professional, service = appointment0.service, price = 1, duration = timedelta(hours = 1))
        ProfessionalService.objects.create(professional = appointment0.professional, service = service, price = 1, duration = timedelta(hours = 1) )
        new_start_at = base + timedelta(hours = 0.5)
        # Act
        with pytest.raises(AppointmentConflict):
            AppointmentService.edit_appointment(appointment1, new_start_at, customer)
        
    
    def test_update_that_provocate_total_overlappint_appointments_are_rejected(self, customer):
        # Arrange
        base = future_midday(hour=10)
        appointment0 = AppointmentFactory(start_at=base, end_at=base + timedelta(hours=1))
        appointment1 = AppointmentFactory()
        full_workday(appointment0.professional, base)
        
        appointment1.professional = appointment0.professional
        appointment1.start_at = base + timedelta(hours = 4) # Comienza mucho despues de la cita anterior, evitando que se solapen
        appointment1.end_at = appointment1.start_at + appointment1.duration
        appointment1.save()
        
        ProfessionalService.objects.create(professional = appointment0.professional, service = appointment0.service, price = 1, duration = timedelta(hours = 1))
        ProfessionalService.objects.create(professional = appointment0.professional, service = appointment1.service, price = 1, duration = timedelta(minutes = 20) )
        new_start_at = base + timedelta(hours = 0.5)
        # Act
        with pytest.raises(AppointmentConflict):
            AppointmentService.edit_appointment(appointment1, new_start_at, customer)
    
    def test_update_that_provocate_consecutive_appointments_are_rejected(self, customer):
        # Arrange
        base = future_midday(hour=10)
        appointment0 = AppointmentFactory(start_at=base, end_at=base + timedelta(hours=1))
        appointment1 = AppointmentFactory()
        full_workday(appointment0.professional, base)
        
        appointment1.professional = appointment0.professional
        appointment1.start_at = base + timedelta(hours = 4) # Comienza mucho despues de la cita anterior, evitando que se solapen
        appointment1.end_at = appointment1.start_at + appointment1.duration
        appointment1.save()
        
        ProfessionalService.objects.create(professional = appointment0.professional, service = appointment0.service, price = 1, duration = timedelta(hours = 1))
        ProfessionalService.objects.create(professional = appointment0.professional, service = appointment1.service, price = 1, duration = timedelta(minutes = 1) )
        new_start_at = appointment0.end_at
        # Act
        AppointmentService.edit_appointment(appointment1, new_start_at, customer)
        appointment1.refresh_from_db()
        
        # Assert
        assert appointment1.start_at == appointment0.end_at
        assert appointment1.professional == appointment0.professional
     
     
@pytest.mark.django_db
class TestAppointmentCancelView:
    
    @pytest.fixture(autouse= True)
    def setup(self, appointment):
        self.appointment = appointment
        self.url = reverse('appointment_cancel', args = [appointment.id])
    
    def test_admin_can_access(self, admin_client):        
        response = admin_client.put(self.url)   
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.cancelled_at != None
    
    def test_professional_owner_can_access(self, user_client_maker):
        profesional_client = user_client_maker(self.appointment.professional)
        response = profesional_client.put(self.url)   
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.cancelled_at != None
    
    def test_customer_owner_can_access(self, user_client_maker):
        customer_client = user_client_maker(self.appointment.customer)
        response = customer_client.put(self.url)   
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.cancelled_at != None
            
    def test_another_professional_cannot_access(self, user_client_maker):
        another_professional_client = user_client_maker(ProfessionalFactory())
        response = another_professional_client.put(self.url)
        
        assert response.status_code == 403
    
    def test_another_customer_cannot_access(self, user_client_maker):
        another_customer_client = user_client_maker(CustomerFactory())
        response = another_customer_client.put(self.url)
        
        assert response.status_code == 403    
        
    def test_non_authenticated_user_cannot_access(self, api_client):
        response = api_client.put(self.url)
        
        assert response.status_code == 401
        
    ### Test de integracion para probar que una cancelacion tardia se marca como late_cancelled
    def test_late_cancelleted_status(self, user_client_maker):
        # Arrange
        owner_customer_client = user_client_maker(self.appointment.customer)
        date = timezone.now() + timedelta(hours= 2)
        self.appointment.start_at = date
        self.appointment.end_at = self.appointment.start_at + self.appointment.duration
        self.appointment.save()
        
        response = owner_customer_client.put(self.url)
        
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.status == Appointment.Status.LATE_CANCELLED
        
    def test_cancelleted_status(self, user_client_maker):
        # Arrange
        owner_customer_client = user_client_maker(self.appointment.customer)
        date = timezone.now() + timedelta(hours= 3)
        self.appointment.start_at = date
        self.appointment.end_at = self.appointment.start_at + self.appointment.duration
        self.appointment.save()
            
        response = owner_customer_client.put(self.url)
            
        self.appointment.refresh_from_db()
        assert response.status_code == 200
        assert self.appointment.status == Appointment.Status.CANCELLED