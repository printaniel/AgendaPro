from rest_framework.permissions import BasePermission
from management_system.models import Appointment, ProfessionalService


class IsEmailVerifiedForBooking(BasePermission):
    message = "Email address must be verified before booking an appointment."

    def has_permission(self, request, view):
        user = request.user
        if not user or not user.is_authenticated:
            return False
        if user.is_staff:
            return True
        if user.role == "customer":
            return bool(user.email_verified)
        return True

class IsProfessionalOrAdmin(BasePermission):
    
    def has_permission(self, request, view):

        if request.user.is_staff:
            return True        
        if request.user.role == 'professional':
            return True       
        return False

class IsCustomerOrAdmin(BasePermission):

    def has_permission(self, request, view):

        if request.user.is_staff:
            return True
        if request.user.role == 'customer':
            return True
        return False
    
class IsOwnerOrAdmin(BasePermission):
    
    def has_object_permission(self, request, view, user_2):
        
        if request.user.is_staff:
             return True

        return request.user == user_2

class IsAppointmentOwnerOrAdmin(BasePermission):

    def has_object_permission(self, request, view, appointment: Appointment):
        if request.user.is_staff:
            return True

        return request.user == appointment.professional or request.user == appointment.customer
    
class IsAppointmentProfessional(BasePermission):

    def has_object_permission(self, request, view, appointment: Appointment):
        return request.user.is_authenticated and request.user == appointment.professional


class IsProfessionalServiceOwnerOrAdmin(BasePermission):
    
    def has_object_permission(self, request, view, professional_service: ProfessionalService):
        if request.user.is_staff:
            return True
        
        return request.user == professional_service.professional