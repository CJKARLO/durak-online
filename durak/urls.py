from django.urls import path

from . import views


urlpatterns = [
    path('', views.home, name='home'),
    path('api/rooms/create/', views.create_room, name='create_room'),
    path('api/rooms/join/', views.join_room, name='join_room'),
    path('api/rooms/<str:code>/state/', views.room_state, name='room_state'),
    path('api/rooms/<str:code>/action/', views.room_action, name='room_action'),
    path('api/rooms/<str:code>/start/', views.start_room, name='start_room'),
]