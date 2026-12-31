from dataclasses import dataclass
from management_system.models import User, Service
from datetime import datetime

@dataclass(frozen= True, slots= True)
class CreateAppointmentCommand:
    customer: User
    professional: User
    service: Service
    start_at: datetime 
    created_by: User
    