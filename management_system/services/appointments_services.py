from management_system.models import Appointment
from management_system.models import Service, User
from management_system.domain.exceptions import (
    ProfessionalDoesNotOfferService,
    EntityNotFound,
    AppointmentConflict,
    InvalidRole
    )
from management_system.domain.commands import CreateAppointmentCommand
from datetime import timedelta
from django.db import transaction
from django.utils import timezone
from django.db import transaction

LATE_CANCELLED_TIME = timedelta(days = 2)

class AppointmentService:
    
    @staticmethod
    @transaction.atomic
    def create_appointment(cmd: CreateAppointmentCommand ) -> Appointment :
        AppointmentService.ensure_professional_offers_service(service = cmd.service,professional = cmd.professional)  
        return Appointment.objects.create(professional = cmd.professional, customer = cmd.customer, start_at = cmd.start_at, service = cmd.service)
    
    @staticmethod 
    def edit_appointment(appointment: Appointment, data: dict, user: User):
        AppointmentService._validate_customer_professional_role(user)
        appointment.start_at = data.get("start_at") if 'start_at' in data else appointment.start_at
        AppointmentService._validate_unique_appointment(appointment)
        appointment.save()

    @staticmethod
    @transaction.atomic
    def cancel_appointment(appointment: Appointment, now = None):     
        now = now or timezone.now()
        late_cancelled = appointment.start_at - now < LATE_CANCELLED_TIME
        if late_cancelled: 
            appointment.status = appointment.Status.LATE_CANCELLED
        else:
            appointment.status = appointment.Status.CANCELLED
        appointment.cancelled_at = now
        appointment.save(update_fields=["status", "cancelled_at"])

    @staticmethod
    def get_not_cancelled_appointment(appointment_id: int):
        appointment = Appointment.objects.filter(id = appointment_id, status = 'confirmed').first()
        if not appointment:
            raise EntityNotFound('not cancelled appointment', appointment_id)
        return appointment
    
    def _validate_customer_professional_role(user: User):
        if not user or user.role not in ['professional', 'customer']:
            raise InvalidRole('create appointment')
         
    def _validate_unique_appointment(appointment: Appointment):
        appointments = Appointment.objects.filter(
            professional = appointment.professional, 
            service = appointment.service, 
            start_at = appointment.start_at,
            cancelled_at = None).exclude(id = appointment.id)
        if appointments.exists():
            raise AppointmentConflict

    def ensure_professional_offers_service(service:Service, professional: User):
        if not professional.professional_services.filter(service = service).exists():
            raise ProfessionalDoesNotOfferService
    
    def _resolve_all_for_create(user: User, data: dict):       
        service = data.get('service')
        professional = user if user.role == 'professional' else data.get('professional')
        customer = user if user.role == 'customer' else data.get('customer')
        start_at = data.get('start_at')
        return (professional, customer, service, start_at)