from django.urls import path

from . import views

app_name = "favorites"
urlpatterns = [
    path("", views.index, name="index"),
    path("folders/new/", views.folder_create, name="folder_create"),
    path("folders/<int:pk>/delete/", views.folder_delete, name="folder_delete"),
    path("folders/<int:pk>/rename/", views.folder_rename, name="folder_rename"),
    path("<int:fav_id>/move/", views.move, name="move"),
]
