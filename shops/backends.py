from django.conf import settings
from django.contrib.auth.backends import BaseBackend, ModelBackend

from .limits import subscription_error
from .models import Shop, User


class ShopBackend(ModelBackend):
    """Check both the individual account and the shop on login and each session."""

    def authenticate(self, request, **credentials):
        user = super().authenticate(request, **credentials)
        return self.allowed_user(user, request)

    def allowed_user(self, user, request=None):
        if user is None:
            return None
        if user.is_superuser:
            return None if settings.CUSTOMER_MODE else user
        if user.shop.status != Shop.Status.ACTIVE:
            if request is not None:
                request.blocked_shop_status = user.shop.status
            return None
        error = subscription_error(user.shop)
        if error:
            if request is not None:
                request.subscription_error = error
                if not settings.CUSTOMER_MODE and user.is_owner and user.shop.is_trial:
                    request.expired_trial_owner = user
            return None
        return user

    def get_user(self, user_id):
        # Load the branch and shop in the same query for the rest of the request.
        try:
            user = User.objects.select_related("branch__shop").get(pk=user_id, is_active=True)
        except User.DoesNotExist:
            return None
        return self.allowed_user(user)

    # BaseBackend delegates async calls to the same two checks above.
    aauthenticate = BaseBackend.aauthenticate
    aget_user = BaseBackend.aget_user
