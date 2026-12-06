from django.contrib.auth import authenticate
from django.contrib.auth.password_validation import validate_password
from rest_framework import serializers
from rest_framework_simplejwt.tokens import RefreshToken
from apps.accounts.models import User


class RegisterSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, min_length=8, validators=[validate_password])
    password_confirm = serializers.CharField(write_only=True)
    # Product/account type chosen at signup. Maps to User.role so a company
    # account is an employer FROM CREATION — no fragile second step required
    # for the account type to be authoritative. "individual"->jobseeker,
    # "company"->employer. Company still completes org onboarding afterwards.
    account_type = serializers.ChoiceField(
        choices=["individual", "company"], required=False, default="individual",
        write_only=True,
    )

    class Meta:
        model = User
        fields = ["email", "first_name", "last_name", "password", "password_confirm", "account_type"]

    def validate_email(self, value):
        if User.objects.filter(email__iexact=value).exists():
            raise serializers.ValidationError("A user with this email already exists.")
        return value.lower()

    def validate(self, attrs):
        if attrs["password"] != attrs["password_confirm"]:
            raise serializers.ValidationError({"password_confirm": "Passwords do not match."})
        return attrs

    def create(self, validated_data):
        validated_data.pop("password_confirm")
        account_type = validated_data.pop("account_type", "individual")
        role = User.Role.EMPLOYER if account_type == "company" else User.Role.JOBSEEKER
        user = User.objects.create_user(
            email=validated_data["email"],
            password=validated_data["password"],
            first_name=validated_data["first_name"],
            last_name=validated_data["last_name"],
        )
        # Persist the authoritative account type at creation.
        if user.role != role:
            user.role = role
            user.save(update_fields=["role"])
        return user


class LoginSerializer(serializers.Serializer):
    email = serializers.EmailField()
    password = serializers.CharField(write_only=True)

    def validate(self, attrs):
        email = attrs["email"].lower()
        password = attrs["password"]
        user = authenticate(request=self.context.get("request"), email=email, password=password)
        if not user:
            raise serializers.ValidationError("Invalid email or password.")
        if not user.is_active:
            raise serializers.ValidationError("This account has been deactivated.")
        if user.is_deleted:
            raise serializers.ValidationError("This account has been deleted.")
        if user.status == "banned":
            raise serializers.ValidationError("This account has been banned.")
        attrs["user"] = user
        return attrs


class TokenResponseSerializer(serializers.Serializer):
    access = serializers.CharField()
    refresh = serializers.CharField()
    user = serializers.SerializerMethodField()

    def get_user(self, obj):
        return UserMeSerializer(obj["user"]).data


class UserMeSerializer(serializers.ModelSerializer):
    avatar_url = serializers.SerializerMethodField()
    full_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id", "uuid", "email", "first_name", "last_name",
            "full_name", "avatar", "avatar_url", "role", "status",
            "created_at", "updated_at",
        ]
        read_only_fields = ["id", "uuid", "email", "role", "status", "created_at", "updated_at"]
        extra_kwargs = {"avatar": {"write_only": True}}

    def get_avatar_url(self, obj):
        if obj.avatar:
            request = self.context.get("request")
            if request:
                return request.build_absolute_uri(obj.avatar.url)
            return obj.avatar.url
        return None


class ChangePasswordSerializer(serializers.Serializer):
    current_password = serializers.CharField(write_only=True)
    new_password = serializers.CharField(write_only=True, min_length=8, validators=[validate_password])
    new_password_confirm = serializers.CharField(write_only=True)

    def validate_current_password(self, value):
        user = self.context["request"].user
        if not user.check_password(value):
            raise serializers.ValidationError("Current password is incorrect.")
        return value

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        return attrs


class PasswordResetRequestSerializer(serializers.Serializer):
    email = serializers.EmailField()


class PasswordResetConfirmSerializer(serializers.Serializer):
    uid = serializers.CharField()
    token = serializers.CharField()
    new_password = serializers.CharField(write_only=True, min_length=8, validators=[validate_password])
    new_password_confirm = serializers.CharField(write_only=True)

    def validate(self, attrs):
        if attrs["new_password"] != attrs["new_password_confirm"]:
            raise serializers.ValidationError({"new_password_confirm": "Passwords do not match."})
        return attrs


class AvatarUploadSerializer(serializers.ModelSerializer):
    class Meta:
        model = User
        fields = ["avatar"]

    def validate_avatar(self, value):
        from django.conf import settings
        from django.core.files.uploadedfile import SimpleUploadedFile
        from apps.core.upload_security import random_upload_name, sanitize_image

        max_size = getattr(settings, "MAX_UPLOAD_SIZE", 10 * 1024 * 1024)
        if value.size > max_size:
            raise serializers.ValidationError(
                f"Image too large. Maximum size is {max_size // (1024 * 1024)} MB."
            )
        # The real format decides, not the client's content type. SVG is refused, huge images are refused,
        # EXIF is dropped, and the stored name is random.
        data, ext, error = sanitize_image(value)
        if error:
            raise serializers.ValidationError(error)
        return SimpleUploadedFile(random_upload_name(f"avatar{ext}"), data)
