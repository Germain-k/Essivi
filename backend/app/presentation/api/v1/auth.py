from fastapi import APIRouter, status

from app.application.use_cases.auth import ClientRegistration
from app.domain.permissions import permissions_for
from app.presentation.api.deps import (
    AuthUC,
    CurrentPrincipal,
    CurrentPrincipalAllowPwdChange,
    UsersUC,
)
from app.presentation.schemas import api as s

router = APIRouter(prefix="/auth", tags=["Authentification"])


@router.post("/login", response_model=s.ChallengeOut, summary="Étape 1 : mot de passe")
async def login(body: s.LoginIn, uc: AuthUC):
    return await uc.login(body.identifier, body.password)


@router.post("/2fa/verify", response_model=s.TokenOut, summary="Étape 2 : code 2FA")
async def verify_2fa(body: s.TwoFactorIn, uc: AuthUC):
    return await uc.verify_two_factor(body.challenge_token, body.code)


@router.post("/2fa/resend", response_model=s.ChallengeOut)
async def resend_2fa(body: s.ResendIn, uc: AuthUC):
    return await uc.resend_otp(body.challenge_token)


@router.post("/refresh", response_model=s.TokenOut)
async def refresh(body: s.RefreshIn, uc: AuthUC):
    return await uc.refresh(body.refresh_token)


@router.post("/logout", status_code=status.HTTP_204_NO_CONTENT)
async def logout(body: s.RefreshIn, uc: AuthUC):
    await uc.logout(body.refresh_token)


@router.post("/logout-all", status_code=status.HTTP_204_NO_CONTENT)
async def logout_all(principal: CurrentPrincipal, uc: AuthUC):
    await uc.logout_all(principal)


@router.post("/change-password", status_code=status.HTTP_204_NO_CONTENT)
async def change_password(body: s.ChangePasswordIn, principal: CurrentPrincipalAllowPwdChange, uc: AuthUC):
    await uc.change_password(principal.user_id, body.current_password, body.new_password)


@router.post("/password-reset/request", status_code=status.HTTP_202_ACCEPTED)
async def password_reset_request(body: s.PasswordResetRequestIn, uc: AuthUC):
    await uc.request_password_reset(body.identifier)
    return {"message": "Si le compte existe, un code de vérification a été envoyé."}


@router.post("/password-reset/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def password_reset_confirm(body: s.PasswordResetConfirmIn, uc: AuthUC):
    await uc.confirm_password_reset(body.identifier, body.code, body.new_password)


@router.post("/totp/enroll", response_model=s.TotpEnrollOut)
async def totp_enroll(principal: CurrentPrincipal, uc: AuthUC):
    return await uc.totp_enroll(principal)


@router.post("/totp/confirm", status_code=status.HTTP_204_NO_CONTENT)
async def totp_confirm(body: s.TotpConfirmIn, principal: CurrentPrincipal, uc: AuthUC):
    await uc.totp_confirm(principal, body.code)


@router.post("/totp/disable", status_code=status.HTTP_204_NO_CONTENT)
async def totp_disable(body: s.TotpDisableIn, principal: CurrentPrincipal, uc: AuthUC):
    await uc.totp_disable(principal, body.password, body.code)


@router.post("/register-client", response_model=s.ClientOut, status_code=status.HTTP_201_CREATED,
             summary="Auto-inscription d'un client (validation par l'entreprise requise)")
async def register_client(body: s.RegisterClientIn, uc: AuthUC):
    return await uc.register_client(ClientRegistration(**body.model_dump()))


@router.get("/me", response_model=s.MeOut)
async def me(principal: CurrentPrincipalAllowPwdChange, users: UsersUC):
    user = await users.get_me(principal)
    data = s.UserOut.model_validate(user).model_dump()
    return s.MeOut(
        **data, permissions=sorted(p.value for p in permissions_for(principal.role)),
        agent_id=principal.agent_id, client_id=principal.client_id,
    )
