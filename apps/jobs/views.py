from django.contrib.auth.decorators import login_required
from django.http import Http404
from django.shortcuts import render

from apps.core.middleware import mark_private
from apps.core.permissions import is_operator

from .models import JobRecord


@login_required
def status(request, pk):
    job = JobRecord.objects.filter(pk=pk).first()
    if job is None or (job.owner_id != request.user.pk and not is_operator(request.user)):
        raise Http404
    return mark_private(render(request, "jobs/_status.html", {"job": job}))
