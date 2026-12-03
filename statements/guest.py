from django.conf import settings
from django.utils.crypto import salted_hmac


def get_guest_session_hash(request, *, create=False):
    session_key = request.session.session_key
    if session_key is None and create:
        request.session.create()
        request.session['statement_guest_initialized'] = True
        session_key = request.session.session_key
    if session_key is None:
        return None
    return salted_hmac(
        'statements.guest_session',
        session_key,
        secret=settings.SECRET_KEY,
    ).hexdigest()
