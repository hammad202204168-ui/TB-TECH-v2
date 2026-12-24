"""Login, tokens and user management."""
from typing import Optional
from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel, ConfigDict, Field
from tbscreen import auth as A
from api.screen import admin_ok, viewer_ok

router = APIRouter()


class Login(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str = Field(..., min_length=1, max_length=60)
    password: str = Field(..., min_length=1, max_length=200)


class Refresh(BaseModel):
    model_config = ConfigDict(extra="forbid")
    refresh_token: str = Field(..., min_length=10, max_length=2000)


class NewUser(BaseModel):
    model_config = ConfigDict(extra="forbid")
    username: str; password: str = Field(..., max_length=200); role: str


class Patch(BaseModel):
    model_config = ConfigDict(extra="forbid")
    role: Optional[str] = None; active: Optional[bool] = None; password: Optional[str] = Field(None, max_length=200)


def _err(e): raise HTTPException(e.status, e.code, headers={"WWW-Authenticate": "Bearer"} if e.status == 401 else None)


@router.post("/api/auth/login")
def login(b: Login):
    try: return A.login(b.username, b.password)
    except A.AuthError as e: _err(e)


@router.post("/api/auth/refresh")
def refresh(b: Refresh):
    try: return A.refresh(b.refresh_token)
    except A.AuthError as e: _err(e)


@router.post("/api/auth/logout")
def logout(b: Refresh): A.logout(b.refresh_token); return dict(ok=True)


@router.get("/api/auth/me", dependencies=[Depends(viewer_ok)])
def me(x_pin: Optional[str] = Header(default=None), authorization: Optional[str] = Header(default=None)):
    u = A.user_from_bearer(authorization)
    return dict(username=u["username"] if u else None, role=A.role_for(x_pin, authorization), via="token" if u else "pin_or_open")


@router.get("/api/auth/users", dependencies=[Depends(admin_ok)])
def users(): return A.list_users()


@router.post("/api/auth/users", dependencies=[Depends(admin_ok)], status_code=201)
def new_user(b: NewUser):
    try: return dict(id=A.create_user(b.username, b.password, b.role))
    except ValueError as e: raise HTTPException(422, str(e))


@router.patch("/api/auth/users/{uid}", dependencies=[Depends(admin_ok)])
def patch_user(uid: int, b: Patch):
    try: return A.update_user(uid, b.role, b.active, b.password)
    except KeyError: raise HTTPException(404, "unknown user")
    except ValueError as e: raise HTTPException(422, str(e))
