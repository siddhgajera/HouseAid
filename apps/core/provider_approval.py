from django.db.models import Q


def approved_provider_profile_q(prefix=""):
    return Q(
        **{
            f"{prefix}is_verified": True,
            f"{prefix}verification_status": "approved",
            f"{prefix}is_active": True,
            f"{prefix}is_blocked": False,
        }
    )


def approved_core_provider_q(prefix=""):
    return Q(**{f"{prefix}is_verified": True}) & approved_provider_profile_q(
        f"{prefix}user__service_provider__"
    )
