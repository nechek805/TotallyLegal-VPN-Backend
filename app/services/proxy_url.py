"""Parse vless/vmess/trojan/ss share URLs into sing-box outbound JSON.

Lets admins paste a connection URL from a VPN reseller / panel instead of
hand-writing the sing-box outbound config.
"""
import base64
import json
from urllib.parse import parse_qs, unquote, urlparse


class ProxyUrlError(ValueError):
    pass


def _b64_decode(data: str) -> str:
    data = data.strip()
    padding = "=" * (-len(data) % 4)
    try:
        return base64.urlsafe_b64decode(data + padding).decode("utf-8")
    except (ValueError, UnicodeDecodeError) as exc:
        raise ProxyUrlError("Could not base64-decode URL payload") from exc


def _query(parsed) -> dict:
    query = parse_qs(parsed.query)
    return {k: v[0] for k, v in query.items()}


def _transport_from_query(q: dict) -> dict | None:
    net = q.get("type", "tcp")
    if net == "ws":
        transport = {"type": "ws", "path": q.get("path", "/")}
        if q.get("host"):
            transport["headers"] = {"Host": q["host"]}
        return transport
    if net == "grpc":
        return {"type": "grpc", "service_name": q.get("serviceName", "")}
    if net == "http":
        return {"type": "http", "path": q.get("path", "/")}
    return None


def _parse_vless(parsed) -> dict:
    if not parsed.username:
        raise ProxyUrlError("vless URL is missing a UUID")
    if not parsed.hostname or not parsed.port:
        raise ProxyUrlError("vless URL is missing host or port")

    q = _query(parsed)
    outbound: dict = {
        "type": "vless",
        "tag": unquote(parsed.fragment) or f"{parsed.hostname}:{parsed.port}",
        "server": parsed.hostname,
        "server_port": parsed.port,
        "uuid": parsed.username,
    }

    flow = q.get("flow")
    if flow:
        outbound["flow"] = flow

    security = q.get("security", "none")
    if security in ("tls", "reality"):
        tls = {"enabled": True, "server_name": q.get("sni") or parsed.hostname}
        if q.get("allowInsecure") == "1":
            tls["insecure"] = True
        if q.get("fp"):
            tls["utls"] = {"enabled": True, "fingerprint": q["fp"]}
        if security == "reality":
            tls["reality"] = {"enabled": True, "public_key": q.get("pbk", ""), "short_id": q.get("sid", "")}
        outbound["tls"] = tls

    transport = _transport_from_query(q)
    if transport:
        outbound["transport"] = transport

    return outbound


def _parse_trojan(parsed) -> dict:
    if not parsed.username:
        raise ProxyUrlError("trojan URL is missing a password")
    if not parsed.hostname or not parsed.port:
        raise ProxyUrlError("trojan URL is missing host or port")

    q = _query(parsed)
    outbound: dict = {
        "type": "trojan",
        "tag": unquote(parsed.fragment) or f"{parsed.hostname}:{parsed.port}",
        "server": parsed.hostname,
        "server_port": parsed.port,
        "password": unquote(parsed.username),
    }

    tls = {"enabled": True, "server_name": q.get("sni") or parsed.hostname}
    if q.get("allowInsecure") == "1":
        tls["insecure"] = True
    outbound["tls"] = tls

    transport = _transport_from_query(q)
    if transport:
        outbound["transport"] = transport

    return outbound


def _parse_vmess(url: str) -> dict:
    payload = url[len("vmess://"):].split("#", 1)[0].split("?", 1)[0]
    try:
        data = json.loads(_b64_decode(payload))
    except json.JSONDecodeError as exc:
        raise ProxyUrlError("Could not decode vmess URL") from exc

    if not data.get("add") or not data.get("id"):
        raise ProxyUrlError("vmess URL is missing server address or uuid")

    outbound: dict = {
        "type": "vmess",
        "tag": data.get("ps") or f"{data.get('add')}:{data.get('port')}",
        "server": data["add"],
        "server_port": int(data.get("port", 0) or 0),
        "uuid": data["id"],
        "security": data.get("scy") or "auto",
        "alter_id": int(data.get("aid", 0) or 0),
    }

    if str(data.get("tls", "")).lower() == "tls":
        outbound["tls"] = {"enabled": True, "server_name": data.get("sni") or data.get("host") or data["add"]}

    net = data.get("net", "tcp")
    if net == "ws":
        transport = {"type": "ws", "path": data.get("path", "/")}
        if data.get("host"):
            transport["headers"] = {"Host": data["host"]}
        outbound["transport"] = transport
    elif net == "grpc":
        outbound["transport"] = {"type": "grpc", "service_name": data.get("path", "")}
    elif net == "h2":
        outbound["transport"] = {"type": "http", "path": data.get("path", "/")}

    return outbound


def _parse_shadowsocks(parsed, url: str) -> dict:
    tag = unquote(parsed.fragment) or parsed.hostname or "shadowsocks"

    if parsed.hostname and parsed.port and parsed.username:
        # SIP002: ss://base64(method:password)@host:port#tag
        # userinfo isn't auto percent-decoded by urlparse, so unquote before
        # treating it as base64 (some links percent-encode '+' and '/').
        userinfo = unquote(parsed.username)
        try:
            method, _, password = _b64_decode(userinfo).partition(":")
        except ProxyUrlError:
            method, _, password = userinfo.partition(":")
        if not method or not password:
            raise ProxyUrlError("Could not parse shadowsocks credentials")
        return {
            "type": "shadowsocks",
            "tag": tag,
            "server": parsed.hostname,
            "server_port": parsed.port,
            "method": method,
            "password": password,
        }

    # Legacy form: ss://base64(method:password@host:port)#tag
    body = url[len("ss://"):].split("#", 1)[0]
    decoded = _b64_decode(body)
    creds, _, hostport = decoded.rpartition("@")
    method, _, password = creds.partition(":")
    host, _, port = hostport.rpartition(":")
    if not (method and password and host and port):
        raise ProxyUrlError("Could not parse shadowsocks URL")
    return {
        "type": "shadowsocks",
        "tag": tag,
        "server": host,
        "server_port": int(port),
        "method": method,
        "password": password,
    }


def parse_proxy_url(url: str) -> dict:
    """Parse a vless/vmess/trojan/ss share URL into a sing-box outbound dict.

    Raises ProxyUrlError if the URL is malformed or the scheme isn't supported.
    """
    url = url.strip()
    if not url or "://" not in url:
        raise ProxyUrlError("Not a valid connection URL")

    scheme = url.split("://", 1)[0].lower()

    if scheme == "vless":
        return _parse_vless(urlparse(url))
    if scheme == "trojan":
        return _parse_trojan(urlparse(url))
    if scheme == "vmess":
        return _parse_vmess(url)
    if scheme == "ss":
        return _parse_shadowsocks(urlparse(url), url)

    raise ProxyUrlError(f"Unsupported URL scheme: {scheme}")
