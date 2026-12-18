import io
import ipaddress
import re
import socket
import subprocess

import segno

IPV4_PATTERN = re.compile(r"\binet\s+(\d+\.\d+\.\d+\.\d+)(?:/\d+)?")
IP_ADDR_LINE = re.compile(r"^\d+:\s+(\S+)\s+inet\s+(\d+\.\d+\.\d+\.\d+)(?:/\d+)?")
IGNORED_IFACE_PREFIXES = ("docker", "br-", "veth", "virbr", "podman", "cni", "flannel")


def _is_usable_lan_ip(value: str) -> bool:
    try:
        address = ipaddress.IPv4Address(value)
    except ipaddress.AddressValueError:
        return False
    return not (address.is_loopback or address.is_link_local or address.is_unspecified)


def _primary_lan_ip() -> str | None:
    for target in (("10.255.255.255", 1), ("8.8.8.8", 80)):
        sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            sock.connect(target)
            candidate = sock.getsockname()[0]
            if _is_usable_lan_ip(candidate):
                return candidate
        except OSError:
            continue
        finally:
            sock.close()
    return None


def _interface_ips() -> list[str]:
    found: list[str] = []
    try:
        output = subprocess.run(
            ["ip", "-4", "-o", "addr", "show", "scope", "global"],
            capture_output=True,
            text=True,
            timeout=2,
            check=False,
        ).stdout
        for line in output.splitlines():
            match = IP_ADDR_LINE.match(line.strip())
            if not match:
                continue
            iface, addr = match.groups()
            if iface.startswith(IGNORED_IFACE_PREFIXES):
                continue
            if _is_usable_lan_ip(addr) and addr not in found:
                found.append(addr)
        if found:
            return found
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        output = subprocess.run(
            ["ifconfig"], capture_output=True, text=True, timeout=2, check=False
        ).stdout
        for match in IPV4_PATTERN.findall(output):
            if _is_usable_lan_ip(match) and match not in found:
                found.append(match)
        if found:
            return found
    except (OSError, subprocess.SubprocessError):
        pass
    try:
        for info in socket.getaddrinfo(socket.gethostname(), None, socket.AF_INET):
            candidate = str(info[4][0])
            if _is_usable_lan_ip(candidate) and candidate not in found:
                found.append(candidate)
    except OSError:
        pass
    return found


def detect_lan_hosts() -> list[str]:
    """Return reachable local IPv4 addresses with the default route first."""
    hosts: list[str] = []
    primary = _primary_lan_ip()
    if primary:
        hosts.append(primary)
    for ip in _interface_ips():
        if ip not in hosts:
            hosts.append(ip)
    return hosts or ["127.0.0.1"]


def pad_url(host: str, port: int, token: str) -> str:
    """Build the full tablet drawing URL for a host, port, and session token."""
    return f"http://{host}:{port}/?token={token}"


def render_qr_svg(url: str) -> str:
    """Render a scalable inline SVG QR code with a standard quiet zone."""
    buffer = io.BytesIO()
    segno.make(url, error="m").save(
        buffer,
        kind="svg",
        xmldecl=False,
        omitsize=True,
        border=4,
        dark="#000000",
        light="#ffffff",
    )
    return buffer.getvalue().decode("utf-8")
