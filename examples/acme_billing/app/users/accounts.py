from app.auth.permissions import require_role
from app.web import HTTPError, Router

router = Router(prefix="/users")
SEAT_LIMITS = {"starter": 5, "pro": 50, "enterprise": 10_000}
MEMBERS = {}


@router.post("/invite")
@require_role("owner", "billing_admin")
def invite_user(user, email, plan="starter"):
    team = MEMBERS.setdefault(user["org"], [])
    if len(team) >= SEAT_LIMITS[plan]:
        raise HTTPError(402, "seat limit reached, upgrade plan")
    if "@" not in email:
        raise HTTPError(400, "invalid email")
    team.append(email)
    return {"invited": email, "seats_used": len(team)}
