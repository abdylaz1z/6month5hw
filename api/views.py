
from rest_framework import generics, status, permissions, viewsets
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView
from django.contrib.auth import get_user_model
from django.contrib.auth.password_validation import validate_password
from django.shortcuts import get_object_or_404, redirect

from .models import Link
from .serializers import UserSerializer, RegisterSerializer, ChangePasswordSerializer, LinkSerializer
from .permissions import IsOwnerOrAdmin
from rest_framework import mixins
from django.db.models import Q
User = get_user_model()

# Регистрация
class RegisterView(generics.CreateAPIView):
    serializer_class = RegisterSerializer
    permission_classes = [permissions.AllowAny]

    def create(self, request, *args, **kwargs):
        serializer = self.get_serializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = serializer.save()
        refresh = RefreshToken.for_user(user)
        data = {
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'user': UserSerializer(user).data
        }
        return Response(data, status=status.HTTP_201_CREATED)

# JWT Login (кастомный ответ)
class CustomTokenObtainPairView(TokenObtainPairView):
    def post(self, request, *args, **kwargs):
        response = super().post(request, *args, **kwargs)
        if response.status_code == 200:
            user = User.objects.get(email=request.data['email'])
            data = response.data
            data['user'] = UserSerializer(user).data
            response.data = data
        return response

# Logout (blacklist refresh)
class LogoutView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def post(self, request):
        try:
            refresh_token = request.data['refresh']
            token = RefreshToken(refresh_token)
            token.blacklist()
            return Response(status=status.HTTP_205_RESET_CONTENT)
        except Exception:
            return Response(status=status.HTTP_400_BAD_REQUEST)

# Профиль
class ProfileView(generics.RetrieveUpdateAPIView):
    serializer_class = UserSerializer
    permission_classes = [permissions.IsAuthenticated]

    def get_object(self):
        return self.request.user

# Смена пароля
class ChangePasswordView(APIView):
    permission_classes = [permissions.IsAuthenticated]
    def post(self, request):
        serializer = ChangePasswordSerializer(data=request.data)
        serializer.is_valid(raise_exception=True)
        user = request.user
        if not user.check_password(serializer.validated_data['old_password']):
            return Response({'old_password': 'Wrong password.'}, status=400)
        try:
            validate_password(serializer.validated_data['new_password'], user)
        except Exception as e:
            return Response({'new_password': e.messages}, status=400)
        user.set_password(serializer.validated_data['new_password'])
        user.save()
        return Response({'detail': 'Password changed.'})

# CRUD для Link
class LinkViewSet(viewsets.ModelViewSet):
    serializer_class = LinkSerializer
    permission_classes = [permissions.IsAuthenticated, IsOwnerOrAdmin]

    def get_queryset(self):
        user = self.request.user
        if user.role == 'admin':
            return Link.objects.all()
        return Link.objects.filter(
            Q(owner=user) | Q(is_public=True)
        ).distinct()

    def perform_create(self, serializer):
        serializer.save(owner=self.request.user)

# Редирект по short_code
class RedirectView(APIView):
    permission_classes = []
    authentication_classes = []
    def get(self, request, short_code):
        link = get_object_or_404(Link, short_code=short_code, is_public=True)
        return redirect(link.target_url)

# Google OAuth endpoint (обработка кода, выдача JWT)
from social_django.utils import load_strategy, load_backend
from social_core.exceptions import AuthException

class GoogleAuthView(APIView):
    permission_classes = [permissions.AllowAny]
    def post(self, request):
        code = request.data.get('code')
        if not code:
            return Response({'detail': 'No code provided.'}, status=400)
        strategy = load_strategy(request)
        backend = load_backend(strategy, 'google-oauth2', redirect_uri=None)
        try:
            user = backend.auth_complete()
        except AuthException as e:
            return Response({'detail': str(e)}, status=400)
        refresh = RefreshToken.for_user(user)
        data = {
            'access': str(refresh.access_token),
            'refresh': str(refresh),
            'user': UserSerializer(user).data
        }
        return Response(data)
