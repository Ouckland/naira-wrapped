from django.shortcuts import render

from statements.guest import get_guest_session_hash

from .services import build_guest_insights


def overview(request):
    return render(request, 'analytics/overview.html', {
        'currencies': build_guest_insights(get_guest_session_hash(request)),
    })
