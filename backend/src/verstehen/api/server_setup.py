from typing import Annotated

from fastapi import APIRouter, Body, Depends, Request
from pydantic import BaseModel, Field
from starlette.responses import Response

from verstehen.api.auth import DeviceList, PairingCodeResponse
from verstehen.api.sessions import ApiError, Ok
from verstehen.api.sync import (
    SyncServiceDependency,
    SyncStatusResponse,
    SyncStoreDependency,
    build_sync_status,
)
from verstehen.providers.accounts import Account
from verstehen.providers.chatgpt.sign_in import SignInStatus
from verstehen.providers.claude_code.binary import BinaryStatus
from verstehen.providers.codex.sign_in import CodexSignIn, CodexStatus
from verstehen.sync.provision import (
    ServerChatGPTSignInInput,
    ServerInstallInput,
    ServerInstallService,
    ServerInstallStatus,
    ServerOAuthService,
    ServerProxy,
    ServerSetupError,
    ServerSignInResponse,
    json_object,
    trust_host_key,
    validate_host,
    validate_ssh_user,
)


def get_server_proxy(request: Request) -> ServerProxy:
    return request.app.state.server_proxy


def get_server_install_service(request: Request) -> ServerInstallService:
    return request.app.state.server_install_service


def get_server_oauth_service(request: Request) -> ServerOAuthService:
    return request.app.state.server_oauth_service


ServerProxyDependency = Annotated[ServerProxy, Depends(get_server_proxy)]
ServerInstallDependency = Annotated[
    ServerInstallService, Depends(get_server_install_service)
]
ServerOAuthDependency = Annotated[ServerOAuthService, Depends(get_server_oauth_service)]

router = APIRouter(
    responses={
        400: {"model": ApiError},
        401: {"model": ApiError},
        404: {"model": ApiError},
        409: {"model": ApiError},
        502: {"model": ApiError},
    }
)


class TrustHostInput(BaseModel):
    host: str
    ssh_port: int = Field(default=22, ge=1, le=65535)
    fingerprint_sha256: str


class ServerConnectInput(BaseModel):
    host: str
    server_port: int = Field(default=8420, ge=1, le=65535)
    pairing_code: str | None = Field(default=None, repr=False)
    token: str | None = Field(default=None, repr=False)
    device_name: str = "Laptop"
    ssh_user: str | None = None
    ssh_port: int | None = Field(default=None, ge=1, le=65535)


@router.post(
    "/api/server/install",
    status_code=202,
    response_model=ServerInstallStatus,
)
async def start_server_install(
    body: ServerInstallInput,
    install_service: ServerInstallDependency,
):
    return install_service.start(body)


@router.get("/api/server/install", response_model=ServerInstallStatus)
async def get_server_install_status(
    install_service: ServerInstallDependency,
) -> ServerInstallStatus:
    return install_service.status


@router.post("/api/server/trust-host", response_model=Ok)
async def trust_server_host(
    body: TrustHostInput,
    install_service: ServerInstallDependency,
):
    await trust_host_key(
        install_service.ssh_backend,
        body.host,
        body.ssh_port,
        body.fingerprint_sha256,
        install_service.known_hosts_path,
    )
    return Ok()


@router.post("/api/server/connect", response_model=SyncStatusResponse)
async def connect_existing_server(
    body: ServerConnectInput,
    sync_store: SyncStoreDependency,
    sync_service: SyncServiceDependency,
    proxy: ServerProxyDependency,
):
    host = validate_host(body.host)
    ssh_user = (body.ssh_user or "").strip()
    ssh_user = validate_ssh_user(ssh_user) if ssh_user else None
    pairing_code = (body.pairing_code or "").strip()
    token = (body.token or "").strip()
    if not pairing_code and not token:
        raise ServerSetupError(400, "Provide either a pairing code or a bearer token.")

    server_url = f"http://{host}:{body.server_port}"
    if pairing_code:
        device_name = body.device_name.strip() or "Laptop"
        response = await proxy.send(
            "POST",
            server_url,
            "/api/auth/pair",
            json_body={"code": pairing_code, "device_name": device_name},
            timeout=10.0,
        )
        if response.status_code >= 400:
            message = json_object(response).get("error")
            raise ServerSetupError(
                response.status_code, message or "Failed to pair with sync server."
            )
        paired = response.json()
        token, device_id = str(paired["token"]), str(paired["device_id"])
    else:
        response = await proxy.send(
            "GET", server_url, "/api/auth/devices", token=token, timeout=10.0
        )
        if response.status_code == 401:
            raise ServerSetupError(
                401, "Server rejected the bearer token.", code="server_unauthorized"
            )
        if response.status_code >= 400:
            raise ServerSetupError(
                response.status_code, f"Server returned HTTP {response.status_code}."
            )
        device_id = response.json().get("current_device_id") or None

    await sync_service.configure(
        server_url,
        token,
        ssh_user=ssh_user,
        ssh_port=body.ssh_port,
        server_device_id=device_id,
    )
    return await build_sync_status(sync_store, sync_service)


@router.post("/api/server/disconnect", response_model=SyncStatusResponse)
async def disconnect_server(
    sync_store: SyncStoreDependency,
    sync_service: SyncServiceDependency,
    oauth_service: ServerOAuthDependency,
) -> SyncStatusResponse:
    await oauth_service.cancel()
    await sync_service.disconnect()
    return await build_sync_status(sync_store, sync_service)


@router.get("/api/server/accounts/claude-code", response_model=BinaryStatus)
async def get_server_claude_code(proxy: ServerProxyDependency):
    return (await proxy.request("GET", "/api/accounts/claude-code")).json()


@router.get("/api/server/accounts/chatgpt", response_model=list[Account])
async def list_server_chatgpt_accounts(proxy: ServerProxyDependency):
    return (await proxy.request("GET", "/api/accounts/chatgpt")).json()


@router.post("/api/server/accounts/chatgpt", response_model=ServerSignInResponse)
async def start_server_chatgpt_sign_in(
    oauth_service: ServerOAuthDependency,
    response: Response,
    body: ServerChatGPTSignInInput | None = Body(default=None),
):
    result = await oauth_service.start_sign_in(body or ServerChatGPTSignInInput())
    response.headers["Cache-Control"] = "no-store"
    return result


@router.get(
    "/api/server/accounts/chatgpt/sign-in/{sign_in_id}",
    response_model=SignInStatus,
)
async def get_server_chatgpt_sign_in_status(
    sign_in_id: str,
    oauth_service: ServerOAuthDependency,
):
    return await oauth_service.poll_status(sign_in_id)


@router.delete("/api/server/accounts/chatgpt/{account_id}", status_code=204)
async def remove_server_chatgpt_account(
    account_id: str,
    proxy: ServerProxyDependency,
    oauth_service: ServerOAuthDependency,
):
    await proxy.request("DELETE", f"/api/accounts/chatgpt/{account_id}")
    await oauth_service.cancel_for_account(account_id)
    return Response(status_code=204)


@router.get("/api/server/accounts/codex", response_model=CodexStatus)
async def get_server_codex(proxy: ServerProxyDependency, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return (await proxy.request("GET", "/api/accounts/codex")).json()


@router.post("/api/server/accounts/codex/sign-in", response_model=CodexSignIn)
async def start_server_codex_sign_in(proxy: ServerProxyDependency, response: Response):
    response.headers["Cache-Control"] = "no-store"
    return (await proxy.request("POST", "/api/accounts/codex/sign-in")).json()


@router.get(
    "/api/server/accounts/codex/sign-in/{sign_in_id}", response_model=CodexSignIn
)
async def get_server_codex_sign_in_status(
    sign_in_id: str, proxy: ServerProxyDependency, response: Response
):
    response.headers["Cache-Control"] = "no-store"
    path = f"/api/accounts/codex/sign-in/{sign_in_id}"
    return (await proxy.request("GET", path)).json()


@router.delete(
    "/api/server/accounts/codex/sign-in/{sign_in_id}", response_model=CodexSignIn
)
async def cancel_server_codex_sign_in(
    sign_in_id: str, proxy: ServerProxyDependency, response: Response
):
    response.headers["Cache-Control"] = "no-store"
    path = f"/api/accounts/codex/sign-in/{sign_in_id}"
    return (await proxy.request("DELETE", path)).json()


@router.delete("/api/server/accounts/codex", status_code=204)
async def sign_out_server_codex(proxy: ServerProxyDependency):
    await proxy.request("DELETE", "/api/accounts/codex")
    return Response(status_code=204)


@router.get("/api/server/devices", response_model=DeviceList)
async def list_server_devices(proxy: ServerProxyDependency):
    response = await proxy.request("GET", "/api/auth/devices")
    return DeviceList(devices=response.json().get("devices", []))


@router.post("/api/server/pairing-code", response_model=PairingCodeResponse)
async def create_server_pairing_code(proxy: ServerProxyDependency):
    return (await proxy.request("POST", "/api/auth/pairing-code")).json()


@router.delete("/api/server/devices/{id}", response_model=Ok)
async def revoke_server_device(id: str, proxy: ServerProxyDependency):
    await proxy.request("DELETE", f"/api/auth/devices/{id}")
    return Ok()
