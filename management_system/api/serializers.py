from rest_framework import serializers
from management_system.models import (
    User,
    Service,
    ProfessionalService,
    Appointment,
    ProfessionalBlockedTime,
    WorkTimeSlot,
    DayOfWeek,
)
from django.utils import timezone
from django.contrib.auth import password_validation
from django.core.exceptions import ValidationError as DjangoValidationError

class ReadUserSerializer(serializers.ModelSerializer):
    email = serializers.EmailField()
    id = serializers.IntegerField()
    class Meta:
        model = User
        fields = ['id','username', 'email']
    
class UserRegisterSerilizer(serializers.ModelSerializer):
    
    password = serializers.CharField(write_only = True)
    email = serializers.EmailField(required = True)
    
    class Meta:
        model = User
        fields = ['id','username', 'password', 'email']
        read_only_fields = ['id']
        
    def validate(self, attrs):
        candidate = User(username = attrs.get('username',''), email = attrs.get('email',''))
        
        try:
            password_validation.validate_password(attrs['password'], user = candidate)
        except DjangoValidationError as e:
            raise serializers.ValidationError({"password":list(e.messages)})
        return attrs    
        
    def create(self, validated_data):       
        password = validated_data.pop("password")
        user = User.objects.create_user(password = password, **validated_data)
        return user
        
class UserUpdateSerializer(serializers.ModelSerializer):
    email = serializers.EmailField()
      
    class Meta:
        model = User
        fields = ['id','username','email']
        read_only_fields = ['id']
        
    def update(self, instance: User, validated_data):       
        if 'username' in validated_data:
            instance.username = validated_data.pop('username')
    
        if 'email' in validated_data:
            instance.email = validated_data.pop('email')
        instance.save()
    
        return instance
    
    
class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only = True)
    new_password = serializers.CharField(write_only = True)
    
    def validate_current_password(self, current_password):
        user = self.context['request'].user
        if not user.check_password(current_password):
            raise serializers.ValidationError("Current password is incorrect")
        return current_password
    
    def validate_new_password(self, new_password):
        user = self.context['request'].user
        try:
            password_validation.validate_password(new_password, user = user)
        except DjangoValidationError as e:
                raise serializers.ValidationError({"password":list(e.messages)})
        return new_password
        
    
    
    
      
class PublicProfessionalSerializer(serializers.ModelSerializer):    
    services = serializers.StringRelatedField(many = True)
    class Meta:
        model = User
        fields = ['username','services']
        
class PrivateProfessionalSerializer(serializers.ModelSerializer):   
    services = serializers.StringRelatedField(many = True)
    email = serializers.EmailField()
    id = serializers.IntegerField() 
    class Meta:
        model = User
        fields = ['id','username', 'email', 'services']
        
class CustomerSerializer(serializers.ModelSerializer):
    email = serializers.EmailField()
    id = serializers.IntegerField()
    class Meta:
        model = User
        fields = ['id','username', 'email']

        

class ServiceSerializer(serializers.ModelSerializer):

    id = serializers.IntegerField(read_only = True)

    class Meta:
        model = Service
        fields = ['id','service_name']

class ProfessionalServiceSerializer(serializers.ModelSerializer):

    id = serializers.IntegerField(read_only = True)
    professional = serializers.StringRelatedField(read_only = True)
    description = serializers.CharField(required = True)
    service_name = serializers.StringRelatedField(source = 'service')
    professional = serializers.StringRelatedField()
        
    class Meta:
        model = ProfessionalService
        fields = ['id','professional','service_name', 'price', 'duration', 'description']

    def validate_price(self, price):
        if price < 0:
            raise serializers.ValidationError(detail = 'The price cannot be less than 0')
        return price
    
class ProfessionalServiceCreateSerializer(ProfessionalServiceSerializer):
    service = serializers.PrimaryKeyRelatedField(queryset = Service.objects.all(), write_only = True)
    
    class Meta:
        model = ProfessionalService
        fields = ['id','professional','service_name','service', 'price', 'duration', 'description']
    
class BaseAppointmentSerializer(serializers.ModelSerializer):

    customer = serializers.PrimaryKeyRelatedField(queryset = User.objects.filter(role = 'customer'), write_only = True, required = False)
    customer_name = serializers.StringRelatedField(source = 'customer', read_only = True)
    professional = serializers.PrimaryKeyRelatedField(queryset = User.objects.filter(role = 'professional'), write_only = True, required = False)
    professional_name = serializers.StringRelatedField(source = 'professional', read_only = True)

    id = serializers.IntegerField(read_only = True)

    class Meta:
        model = Appointment
        fields = ['id','customer_name','customer','professional_name','professional','service', 'start_at']
    
    def validate_start_at(self, start_at):
        if start_at < timezone.now():
            raise serializers.ValidationError('The appointment date must be in the future')
        return start_at 
    
class CustomerAppointmentSerializer(BaseAppointmentSerializer):
    professional = serializers.PrimaryKeyRelatedField(queryset = User.objects.filter(role = 'professional'), write_only = True, required = True)

class ProfessionalAppointmentSerializer(BaseAppointmentSerializer):
    customer = serializers.PrimaryKeyRelatedField(queryset = User.objects.filter(role = 'customer'), write_only = True, required = True)

class ReadAppointmentSerializer(serializers.ModelSerializer):
    
    customer_name = serializers.StringRelatedField(source = 'customer')
    professional_name = serializers.StringRelatedField(source = 'professional')
    service_name = serializers.StringRelatedField(source = 'service')
    
    class Meta:
        model = Appointment
        fields = ['customer_name', 'professional_name', 'service_name', 'start_at', 'status']
        
class AppointmentUpdateSerializer(serializers.ModelSerializer):

    class Meta: 
        model = Appointment
        fields = ["start_at"]

    def validate_start_at(self, start_at):
        if start_at < timezone.now():
            raise serializers.ValidationError('The appointment date must be in the future')
        return start_at       


class WorkDayInputSerializer(serializers.Serializer):
    """Valida UN día. No toca la DB."""
    day        = serializers.ChoiceField(choices=DayOfWeek.choices)
    start_time = serializers.TimeField()
    end_time   = serializers.TimeField()

    def validate(self, attrs):
        if attrs["end_time"] <= attrs["start_time"]:
            raise serializers.ValidationError(
                {"end_time": "end_time debe ser mayor que start_time."}
            )
        return attrs


class WorkScheduleSerializer(serializers.Serializer):
    """Valida el payload completo.  reemplazo total."""
    work_days = WorkDayInputSerializer(many=True, allow_empty=True)

    def validate_work_days(self, value):
        intervals_by_day = {}
        for item in value:
            intervals_by_day.setdefault(item["day"], []).append(item)

        for day, intervals in intervals_by_day.items():
            intervals.sort(key=lambda item: (item["start_time"], item["end_time"]))
            for previous, current in zip(intervals, intervals[1:]):
                if current["start_time"] < previous["end_time"]:
                    raise serializers.ValidationError(
                        f"Intervalos solapados para {day}: "
                        f"{previous['start_time']}-{previous['end_time']} y "
                        f"{current['start_time']}-{current['end_time']}"
                    )
        return value


class WorkTimeSlotOutputSerializer(serializers.ModelSerializer):
    class Meta:
        model  = WorkTimeSlot
        fields = ["id", "day", "start_time", "end_time"]


class AvailabilityQuerySerializer(serializers.Serializer):
    professional = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role=User.Role.PROFESSIONAL)
    )
    service = serializers.PrimaryKeyRelatedField(queryset=Service.objects.all())
    date = serializers.DateField()

    def validate_date(self, date):
        if date < timezone.localdate():
            raise serializers.ValidationError(
                "The availability date cannot be in the past"
            )
        return date


class BlockedTimeCreateSerializer(serializers.Serializer):
    date = serializers.DateField()
    start_time = serializers.TimeField()
    end_time = serializers.TimeField()
    professional = serializers.PrimaryKeyRelatedField(
        queryset=User.objects.filter(role=User.Role.PROFESSIONAL),
        required=False,
        write_only=True,
    )


class BlockedTimeUpdateSerializer(serializers.Serializer):
    date = serializers.DateField(required=False)
    start_time = serializers.TimeField(required=False)
    end_time = serializers.TimeField(required=False)


class BlockedTimeOutputSerializer(serializers.ModelSerializer):
    class Meta:
        model = ProfessionalBlockedTime
        fields = ["id", "date", "start_time", "end_time"]
    




