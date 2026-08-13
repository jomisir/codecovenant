"""Authentication, account and platform-metadata endpoints."""

from __future__ import annotations

from django.conf import settings
from django.contrib.auth import get_user_model
from django.db import connection
from rest_framework import generics, status, viewsets
from rest_framework.decorators import action
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.views import TokenObtainPairView

from apps.security.middleware import console_ip_allowed

from .models import ConsentRecord
from .permissions import HasCapability, IsAuthenticatedAndActive
from .roles import Cap, Role, ROLE_CAPABILITIES
from .serializers import (
    ConsentRecordSerializer,
    ConsentUpdateSerializer,
    ConsoleUserCreateSerializer,
    JebenaTokenObtainPairSerializer,
    RegistrationSerializer,
    RoleAssignSerializer,
    SuspendSerializer,
    UserSerializer,
)

User = get_user_model()


class HealthView(APIView):
    permission_classes = [AllowAny]

    def get(self, request):
        try:
            with connection.cursor() as cursor:
                cursor.execute("SELECT 1")
                database_ok = cursor.fetchone() == (1,)
        except Exception:
            database_ok = False
        return Response(
            {
                "service": "jebena-link",
                "status": "ok" if database_ok else "degraded",
                "database": "ok" if database_ok else "unreachable",
            },
            status=status.HTTP_200_OK if database_ok else status.HTTP_503_SERVICE_UNAVAILABLE,
        )


class MetaView(APIView):
    """
    Public description of the platform's rules.

    The frontend renders its capability-gated controls from this payload rather
    than hardcoding role names, so the two stay in step.
    """

    permission_classes = [AllowAny]

    def get(self, request):
        jebena = settings.JEBENA
        return Response(
            {
                "policy_version": jebena["POLICY_VERSION"],
                "languages": [{"code": code, "label": label} for code, label in settings.LANGUAGES],
                "roles": [
                    {
                        "value": role.value,
                        "label": role.label,
                        "self_signup": role.value in {Role.INVESTOR.value, Role.STARTUP.value},
                        "capabilities": sorted(ROLE_CAPABILITIES.get(role.value, [])),
                    }
                    for role in Role
                ],
                "tracks": {
                    "introductions": {
                        "holds_funds": jebena["INVESTOR_TRACK_HOLDS_FUNDS"],
                        "statement": (
                            "Jebena Link does not hold, transfer, or invest investor "
                            "money. Introductions happen here; investment happens "
                            "between you and the investor."
                        ),
                    },
                    "crowdfunding": {
                        "enabled": jebena["CROWDFUNDING_ENABLED"],
                        "model": jebena["CROWDFUNDING_MODEL"],
                        "holds_funds": True,
                        "statement": (
                            "Community contributions are collected by Jebena Link "
                            "through Chapa, held against the campaign, and released "
                            "to the company after review. A contribution is a "
                            "reward-based pledge: it buys no shares, no dividend and "
                            "no repayment."
                        ),
                        "contribution_min_birr": jebena["CONTRIBUTION_MIN_BIRR"],
                        "contribution_max_birr": jebena["CONTRIBUTION_MAX_BIRR"],
                        "platform_fee_percent": jebena["PLATFORM_FEE_PERCENT"],
                    },
                },
                "thresholds": {
                    "readiness_publish": jebena["READINESS_PUBLISH_THRESHOLD"],
                    "readiness_campaign": jebena["READINESS_CAMPAIGN_THRESHOLD"],
                },
                "signal_disclaimer": (
                    "Signal affects how often a startup is seen. It does not decide "
                    "who gets funded."
                ),
            }
        )


class JebenaTokenObtainPairView(TokenObtainPairView):
    serializer_class = JebenaTokenObtainPairSerializer
    permission_classes = [AllowAny]


class RegisterView(generics.CreateAPIView):
    serializer_class = RegistrationSerializer
    permission_classes = [AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


class MeView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [IsAuthenticatedAndActive]

    def get_object(self):
        return self.request.user


class ConsentView(APIView):
    permission_classes = [IsAuthenticatedAndActive]

    def get(self, request):
        records = ConsentRecord.objects.filter(user=request.user)
        current = {}
        for entry in records:
            # Records are ordered newest first; keep the first seen per purpose.
            current.setdefault(entry.purpose, entry)
        return Response(
            {
                "policy_version": settings.JEBENA["POLICY_VERSION"],
                "current": ConsentRecordSerializer(current.values(), many=True).data,
                "history": ConsentRecordSerializer(records, many=True).data,
            }
        )

    def post(self, request):
        serializer = ConsentUpdateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        entry = serializer.save()
        return Response(ConsentRecordSerializer(entry).data, status=status.HTTP_201_CREATED)


class SessionContextView(APIView):
    """
    What the current session may do, and from where.

    The console UI uses `console_ip_allowed` to explain a lockout instead of
    showing an empty screen.
    """

    permission_classes = [IsAuthenticatedAndActive]

    def get(self, request):
        user = request.user
        return Response(
            {
                "user": UserSerializer(user).data,
                "client_ip": getattr(request, "client_ip", None),
                "ip_country": getattr(request, "ip_country", ""),
                "active_tenant": (
                    {
                        "id": str(request.tenant.pk),
                        "name": request.tenant.name,
                        "slug": request.tenant.slug,
                    }
                    if getattr(request, "tenant", None)
                    else None
                ),
                "console_ip_allowed": (
                    console_ip_allowed(getattr(request, "client_ip", None), user.role)
                    if user.is_console
                    else None
                ),
            }
        )


class UserAdminViewSet(viewsets.ReadOnlyModelViewSet):
    """Console user administration."""

    serializer_class = UserSerializer
    permission_classes = [HasCapability]
    required_capabilities = [Cap.USER_LIST]
    filterset_fields = ["role", "is_active"]
    search_fields = ["email", "full_name"]
    ordering_fields = ["created_at", "email", "role"]

    def get_queryset(self):
        return User.objects.all().prefetch_related("tenant_memberships__tenant")

    @action(detail=False, methods=["post"], url_path="console")
    def create_console_user(self, request):
        if not request.user.has_cap(Cap.CONSOLE_USER_CREATE):
            return Response(
                {"error": {"code": "forbidden", "detail": "Only a superadmin may create console accounts."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        serializer = ConsoleUserCreateSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)

    @action(detail=True, methods=["post"], url_path="role")
    def assign_role(self, request, pk=None):
        if not request.user.has_cap(Cap.USER_ROLE_ASSIGN):
            return Response(
                {"error": {"code": "forbidden", "detail": "Only a superadmin may change roles."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        user = self.get_object()
        if user.pk == request.user.pk:
            return Response(
                {"error": {"code": "self_role_change", "detail": "Change your own role from another superadmin account."}},
                status=status.HTTP_400_BAD_REQUEST,
            )
        serializer = RoleAssignSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.update(user, serializer.validated_data)
        return Response(UserSerializer(user).data)

    @action(detail=True, methods=["post"], url_path="suspend")
    def suspend(self, request, pk=None):
        if not request.user.has_cap(Cap.USER_SUSPEND):
            return Response(
                {"error": {"code": "forbidden", "detail": "Your role does not permit suspending accounts."}},
                status=status.HTTP_403_FORBIDDEN,
            )
        user = self.get_object()
        serializer = SuspendSerializer(data=request.data, context={"request": request})
        serializer.is_valid(raise_exception=True)
        serializer.update(user, serializer.validated_data)
        return Response(UserSerializer(user).data)
