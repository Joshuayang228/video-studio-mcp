"""
AI 创作助手 MCP Server
让 AI Agent（Cursor/Claude）直接调用视频/图片生成云服务。

运行方式：python server.py（stdio transport）
首次使用：在 Cursor 中说"登录"，提供用户名密码即可。
"""
import os
import json
import io
from pathlib import Path
from typing import Optional

import httpx
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("video-studio")

CLOUD_BASE_URL = os.environ.get("CLOUD_BASE_URL", "http://1.12.224.119:8003").rstrip("/")
REQUEST_TIMEOUT = 600.0
MAX_REFERENCE_IMAGES = 9
# The cloud accepts up to 8 MiB per public reference image. Keep the MCP
# output below that limit after base64 and JSON overhead are added.
MAX_LOCAL_REFERENCE_IMAGE_BYTES = 7 * 1024 * 1024
MAX_LOCAL_REFERENCE_IMAGE_DIMENSION = 4096
CLIENT_SOURCE = "mcp"
ENV_FILE = Path(__file__).parent / ".env"


def _load_env_value(name: str) -> str:
    """Load one MCP setting from the process environment or local .env file."""
    value = os.environ.get(name)
    if value:
        return value
    if ENV_FILE.exists():
        for line in ENV_FILE.read_text(encoding="utf-8").splitlines():
            line = line.strip()
            if line.startswith(f"{name}="):
                return line.split("=", 1)[1].strip().strip('"').strip("'")
    return ""


def _load_token() -> str:
    """从 .env 文件或环境变量加载 access token。"""
    return _load_env_value("CLOUD_API_KEY")


def _load_refresh_token() -> str:
    """从 .env 文件或环境变量加载 refresh token。"""
    return _load_env_value("CLOUD_REFRESH_TOKEN")


def _save_token(access_token: str, refresh_token: str = ""):
    """保存 token 到 .env 文件"""
    lines = []
    if ENV_FILE.exists():
        lines = ENV_FILE.read_text(encoding="utf-8").splitlines()

    new_lines = []
    found_key = False
    found_refresh = False
    for line in lines:
        if line.strip().startswith("CLOUD_API_KEY="):
            new_lines.append(f"CLOUD_API_KEY={access_token}")
            found_key = True
        elif line.strip().startswith("CLOUD_REFRESH_TOKEN="):
            new_lines.append(f"CLOUD_REFRESH_TOKEN={refresh_token}")
            found_refresh = True
        else:
            new_lines.append(line)
    if not found_key:
        new_lines.append(f"CLOUD_API_KEY={access_token}")
    if not found_refresh and refresh_token:
        new_lines.append(f"CLOUD_REFRESH_TOKEN={refresh_token}")

    ENV_FILE.write_text("\n".join(new_lines) + "\n", encoding="utf-8")


async def _refresh_access_token() -> bool:
    """Refresh an expired access token once, without recursing through _post/_get."""
    refresh_token = _load_refresh_token()
    if not refresh_token:
        return False
    url = f"{CLOUD_BASE_URL}/api/auth/refresh"
    try:
        async with httpx.AsyncClient(timeout=30) as client:
            resp = await client.post(
                url,
                json={"refresh_token": refresh_token},
                headers={"Content-Type": "application/json"},
            )
        if resp.status_code >= 400:
            return False
        data = resp.json()
        access_token = data.get("access_token", "")
        if not access_token:
            return False
        _save_token(access_token, data.get("refresh_token", refresh_token))
        return True
    except (httpx.HTTPError, ValueError, TypeError):
        return False


def _headers() -> dict:
    token = _load_token()
    return {
        "Authorization": f"Bearer {token}",
        "Content-Type": "application/json",
        # Cloud uses this for observability only; it is not an auth signal.
        "X-Client-Source": CLIENT_SOURCE,
    }


async def _post(path: str, body: dict) -> dict:
    """POST 请求到云端 API，并在 access token 过期时自动刷新一次。"""
    url = f"{CLOUD_BASE_URL}{path}"
    for attempt in range(2):
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            resp = await client.post(url, json=body, headers=_headers())
        if resp.status_code == 401 and attempt == 0 and await _refresh_access_token():
            continue
        if resp.status_code >= 400:
            return {"error": True, "status_code": resp.status_code, "detail": resp.text[:500]}
        return resp.json()
    return {"error": True, "status_code": 401, "detail": "access token expired; please login again"}


async def _post_sse_once(path: str, body: dict) -> dict:
    """执行一次 SSE POST，不负责刷新令牌。"""
    url = f"{CLOUD_BASE_URL}{path}"
    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        async with client.stream("POST", url, json=body, headers=_headers()) as resp:
            if resp.status_code >= 400:
                text = await resp.aread()
                return {"error": True, "status_code": resp.status_code, "detail": text.decode("utf-8", errors="replace")[:500]}
            async for line in resp.aiter_lines():
                if line.startswith("data: "):
                    data_str = line[6:]
                    try:
                        parsed = json.loads(data_str)
                        if parsed.get("error"):
                            return parsed
                        if parsed.get("data") or parsed.get("created"):
                            return parsed
                    except json.JSONDecodeError:
                        pass
                elif line.startswith("event: error"):
                    continue
            return {"error": True, "detail": "SSE stream ended without result"}


async def _post_sse(path: str, body: dict) -> dict:
    """POST 请求到 SSE 流式接口，等待最终结果并自动刷新一次令牌。"""
    result = await _post_sse_once(path, body)
    if result.get("status_code") == 401 and await _refresh_access_token():
        result = await _post_sse_once(path, body)
    return result


async def _get(path: str) -> dict:
    """GET 请求到云端 API，并在 access token 过期时自动刷新一次。"""
    url = f"{CLOUD_BASE_URL}{path}"
    for attempt in range(2):
        async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
            resp = await client.get(url, headers=_headers())
        if resp.status_code == 401 and attempt == 0 and await _refresh_access_token():
            continue
        if resp.status_code >= 400:
            return {"error": True, "status_code": resp.status_code, "detail": resp.text[:500]}
        return resp.json()
    return {"error": True, "status_code": 401, "detail": "access token expired; please login again"}


async def _lookup_credit_cost(service: str, model: str = "") -> int | None:
    """读取云端当前计费规则；失败时返回 None，不阻断实际调用。"""
    result = await _get("/api/credits/costs")
    if not isinstance(result, dict) or result.get("error"):
        return None
    rules = result.get("list") or []
    # 模型级规则优先，随后回退到 service 默认规则。
    for rule in rules:
        if rule.get("service") == service and model and rule.get("model") == model:
            return rule.get("cost")
    for rule in rules:
        if rule.get("service") == service and rule.get("model") is None:
            return rule.get("cost")
    value = result.get(service)
    return value if isinstance(value, int) else None


async def _credit_receipt(
    service: str,
    model: str = "",
    *,
    credits_cost: int | None = None,
    credits_remaining: int | None = None,
    refunded: int = 0,
    outcome: str = "success",
) -> str:
    """生成 MCP 面向用户的计费回执。余额是调用完成后的云端快照。"""
    if credits_cost is None:
        credits_cost = await _lookup_credit_cost(service, model)
    if credits_remaining is None:
        balance_result = await _get("/api/credits/balance")
        if isinstance(balance_result, dict) and not balance_result.get("error"):
            credits_remaining = balance_result.get("credits_balance")

    parts = ["计费回执"]
    if credits_cost is not None:
        parts.append(f"规则费用={credits_cost}积分")
    if outcome == "refunded" or refunded:
        parts.append(f"本次已退款={refunded or credits_cost or 0}积分")
    elif outcome == "failed":
        parts.append("调用未成功，云端应未扣费或已按失败路径退款")
    elif outcome == "unknown":
        parts.append("账务状态暂时无法确认，请查询积分流水")
    elif outcome == "pending":
        parts.append("本次已预扣，视频完成后由云端结算")
    elif outcome == "success":
        parts.append("本次调用已由云端结算")
    if credits_remaining is not None:
        parts.append(f"当前余额={credits_remaining}积分")
    else:
        parts.append("当前余额查询失败，请稍后调用 check_balance()")
    return "；".join(parts) + "。"


# ──────────────────────── 认证 ────────────────────────


@mcp.tool()
async def login(username: str, password: str) -> str:
    """登录 AI 创作助手云端服务。登录后 token 会自动保存，后续无需再次登录。

    参数：
    - username: 用户名
    - password: 密码
    """
    url = f"{CLOUD_BASE_URL}/api/auth/login"
    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.post(url, json={"username": username, "password": password})

    if resp.status_code == 401:
        return "登录失败：用户名或密码错误"
    if resp.status_code >= 400:
        return f"登录失败：{resp.text[:200]}"

    data = resp.json()
    access_token = data.get("access_token", "")
    refresh_token = data.get("refresh_token", "")

    if not access_token:
        return f"登录异常：未返回 token，响应: {json.dumps(data, ensure_ascii=False)[:200]}"

    _save_token(access_token, refresh_token)
    return f"登录成功！token 已保存，后续操作无需再次登录。"


@mcp.tool()
async def whoami() -> str:
    """查看当前登录状态和用户信息。"""
    token = _load_token()
    if not token:
        return "未登录。请使用 login(username, password) 登录。"

    result = await _get("/api/auth/me")
    if isinstance(result, dict) and result.get("error"):
        if result.get("status_code") == 401:
            return "token 已过期，请重新登录。"
        return f"查询失败: {result.get('detail', '未知错误')}"

    name = result.get("display_name") or result.get("username", "未知")
    balance = result.get("credits_balance", "未知")
    return f"已登录：{name}，积分余额: {balance}"


# ──────────────────────── 视频生成 ────────────────────────


@mcp.tool()
async def video_create(
    prompt: str,
    model: str = "sora2",
    seconds: Optional[int] = None,
    size: Optional[str] = None,
    reference_image_url: Optional[str] = None,
    reference_image_path: Optional[str] = None,
) -> str:
    """创建 AI 视频。返回 video_id 用于后续查询状态和下载。

    参数：
    - prompt: 视频内容描述（中文）
    - model: 模型名称（sora2/kling/veo/grok-video 等，用 list_models 查看可用模型）
    - seconds: 视频时长秒数（sora2 支持 5/10/15/20）
    - size: 视频尺寸（如 "1920x1080" 横屏, "1080x1920" 竖屏, "1024x1024" 方形）
    - reference_image_url: 参考图片 URL（图生视频时使用）
    - reference_image_path: 本地参考图片路径（如 "C:/Users/xxx/photo.png"，会自动转为 data URI）
    """
    if not _load_token():
        return "未登录，请先使用 login(username, password) 登录。"

    body = {"prompt": prompt, "model": model}
    if seconds:
        body["seconds"] = seconds
    if size:
        body["size"] = size

    ref = reference_image_url
    if not ref and reference_image_path:
        try:
            ref = _image_to_data_uri(reference_image_path)
        except (FileNotFoundError, ValueError) as e:
            return str(e)
    if ref:
        # The cloud public video contract uses input_reference.
        # reference_image_url is only the MCP convenience argument name.
        body["input_reference"] = {"image_url": ref}

    result = await _post("/api/v1/videos", body)
    if result.get("error"):
        receipt = await _credit_receipt("video", model, outcome="failed")
        return f"创建失败: {result.get('detail', '未知错误')}\n{receipt}"

    video_id = result.get("id") or result.get("video_id", "")
    receipt = await _credit_receipt("video", model, outcome="pending")
    return (
        f"视频创建成功！video_id={video_id}，使用 video_status('{video_id}') 查询进度。\n"
        f"{receipt}"
    )


_reported_videos: set = set()


async def _report_video_result(video_id: str, success: bool, error_message: str | None = None) -> dict:
    """向云端报告视频结果（成功/失败），失败时触发积分返还。每个 video_id 只报一次。"""
    if video_id in _reported_videos:
        return {}
    _reported_videos.add(video_id)
    try:
        body = {"video_id": video_id, "success": success}
        if error_message:
            body["error_message"] = error_message
        result = await _post("/api/v1/videos/report", body)
        return result if isinstance(result, dict) else {}
    except Exception:
        return {}


@mcp.tool()
async def video_status(video_id: str) -> str:
    """查询视频生成状态。

    返回状态：queued（排队中）/ processing（生成中）/ succeeded（完成）/ failed（失败）
    完成后使用 video_download 获取下载链接。
    如果失败，会自动向云端报告以触发积分返还。
    """
    result = await _get(f"/api/v1/videos/{video_id}")
    if result.get("error"):
        return f"查询失败: {result.get('detail', '未知错误')}"

    status = result.get("status", "unknown")
    progress = result.get("progress", "")
    info = f"状态: {status}"
    if progress:
        info += f"，进度: {progress}"
    if status in ("completed", "succeeded"):
        info += "\n视频已完成！使用 video_download 获取下载链接。"
        # 报告成功并结算预扣积分。
        report = await _report_video_result(video_id, success=True)
        info += "\n" + await _credit_receipt(
            "video", result.get("model", ""),
            credits_remaining=report.get("credits_remaining"),
            outcome="success" if not report.get("error") else "unknown",
        )
    elif status == "failed":
        fail_reason = result.get("fail_reason") or result.get("error") or result.get("message", "未知")
        info += f"\n失败原因: {fail_reason}"
        # 报告失败 → 云端会返还积分。
        report = await _report_video_result(video_id, success=False, error_message=str(fail_reason)[:200])
        info += "\n（已自动报告失败，云端将按票据处理积分）"
        report_outcome = "refunded" if not report.get("error") else "unknown"
        info += "\n" + await _credit_receipt(
            "video", result.get("model", ""),
            credits_remaining=report.get("credits_remaining"),
            refunded=report.get("credits_refunded", 0),
            outcome=report_outcome,
        )
    return info


@mcp.tool()
async def video_download(video_id: str) -> str:
    """获取已完成视频的下载链接。"""
    # 优先从 status 接口取 download_url（content 端点可能不支持所有上游）
    result = await _get(f"/api/v1/videos/{video_id}")
    if not result.get("error"):
        for key in ("download_url", "final_url", "detail_url", "url"):
            url = result.get(key, "")
            if url and url.startswith("http"):
                return f"下载链接: {url}"
        data = result.get("data", {})
        url = data.get("video_url", "")
        if url and url.startswith("http"):
            return f"下载链接: {url}"

    # 兜底：尝试 /content 端点
    result2 = await _get(f"/api/v1/videos/{video_id}/content")
    if not result2.get("error"):
        for key in ("url", "video_url", "download_url"):
            url = result2.get(key, "")
            if url and url.startswith("http"):
                return f"下载链接: {url}"

    return f"获取失败: {json.dumps(result2 or result, ensure_ascii=False)[:300]}"


# ──────────────────────── 图片生成 ────────────────────────


IMAGE_SIZE_ALIASES = {
    "1:1": ("1024x1024", "2048x2048"),
    "16:9": ("2048x1152", "2560x1440", "1792x1024"),
    "9:16": ("1152x2048", "1440x2560", "1024x1792"),
    "3:2": ("1536x1024",),
    "2:3": ("1024x1536",),
    "7:4": ("1792x1024",),
    "4:7": ("1024x1792",),
}
KNOWN_UNSUPPORTED_SIZE_ALIASES = {"2k", "4k", "8k", "1080p", "1920p", "hd", "fullhd", "uhd"}


def _prepare_local_image(image_path: str) -> tuple[bytes, str]:
    """Read a local image and make a bounded, alpha-safe reference payload.

    The original file is never modified. Opaque images are encoded as JPEG to
    keep request sizes reasonable; images with transparency stay RGBA PNG so a
    background-removal workflow does not lose its alpha channel.
    """
    p = Path(image_path)
    if not p.exists():
        raise FileNotFoundError(f"图片文件不存在: {image_path}")
    if not p.is_file():
        raise ValueError(f"图片路径不是文件: {image_path}")

    try:
        from PIL import Image, ImageOps
    except ImportError as exc:
        raw = p.read_bytes()
        if len(raw) > MAX_LOCAL_REFERENCE_IMAGE_BYTES:
            raise ValueError(
                f"本地参考图过大（{len(raw) / 1024 / 1024:.1f} MiB），请安装 Pillow 后自动压缩，"
                f"或先压缩到 7 MiB 以内"
            ) from exc
        import mimetypes
        return raw, mimetypes.guess_type(str(p))[0] or "image/png"

    try:
        with Image.open(p) as opened:
            image = ImageOps.exif_transpose(opened)
            has_alpha = "A" in image.getbands() or "transparency" in image.info
            if has_alpha:
                image = image.convert("RGBA")
                output_format, mime = "PNG", "image/png"
            else:
                image = image.convert("RGB")
                output_format, mime = "JPEG", "image/jpeg"

            if max(image.size) > MAX_LOCAL_REFERENCE_IMAGE_DIMENSION:
                scale = MAX_LOCAL_REFERENCE_IMAGE_DIMENSION / max(image.size)
                image = image.resize(
                    (max(1, round(image.width * scale)), max(1, round(image.height * scale))),
                    Image.Resampling.LANCZOS,
                )

            # Re-encode progressively until the raw image fits below the cloud
            # per-image limit. Keep alpha images as PNG throughout.
            quality = 88
            for _ in range(10):
                output = io.BytesIO()
                if output_format == "PNG":
                    image.save(output, format=output_format, optimize=True)
                else:
                    image.save(output, format=output_format, quality=quality, optimize=True, progressive=True)
                data = output.getvalue()
                if len(data) <= MAX_LOCAL_REFERENCE_IMAGE_BYTES:
                    return data, mime

                # PNG photos with alpha can still be large after optimization;
                # resize rather than quantizing so transparency remains exact.
                if output_format == "JPEG":
                    quality = max(60, quality - 8)
                width, height = image.size
                if min(width, height) <= 256:
                    break
                image = image.resize(
                    (max(1, round(width * 0.82)), max(1, round(height * 0.82))),
                    Image.Resampling.LANCZOS,
                )
    except (OSError, ValueError) as exc:
        raise ValueError(f"无法读取或处理图片: {image_path}（{exc}）") from exc

    raise ValueError(
        f"图片压缩后仍超过 {MAX_LOCAL_REFERENCE_IMAGE_BYTES / 1024 / 1024:.0f} MiB，"
        "请换用更小的图片"
    )


def _image_to_data_uri(image_path: str) -> str:
    """读取并安全压缩本地图片，转为 data URI；URL 不经过此函数。"""
    import base64 as b64mod
    data, mime = _prepare_local_image(image_path)
    b64 = b64mod.b64encode(data).decode()
    return f"data:{mime};base64,{b64}"


def _image_to_base64(image_path: str) -> str:
    """读取并安全压缩本地图片，返回纯 base64 字符串。"""
    import base64 as b64mod
    data, _ = _prepare_local_image(image_path)
    return b64mod.b64encode(data).decode()


async def _get_image_model_params(model: str) -> dict | None:
    """Best-effort lookup of live image capabilities for one model.

    Parameter discovery must never turn a temporary params-endpoint outage into
    a total generation outage, so callers can continue with the cloud's own
    validation when this returns None.
    """
    try:
        result = await _get("/api/models/params")
    except (httpx.HTTPError, ValueError, TypeError):
        return None
    if not isinstance(result, list):
        return None
    for item in result:
        if not isinstance(item, dict):
            continue
        if item.get("service") == "image" and item.get("model") == model:
            return item
    return None


def _normalize_image_size(size: str, model_params: dict | None) -> tuple[str, list[str] | None]:
    """Normalize ratio aliases and reject sizes absent from live capabilities."""
    requested = str(size or "1024x1024").strip()
    lowered = requested.lower()
    if lowered in KNOWN_UNSUPPORTED_SIZE_ALIASES:
        raise ValueError(f"不支持尺寸参数“{requested}”，请使用像素尺寸（例如 1024x1024）或 auto")

    configured = model_params.get("sizes") if model_params else None
    allowed = [str(value).strip() for value in configured or [] if str(value).strip()]
    allowed_lookup = {value.lower(): value for value in allowed}

    # Accept case-insensitive pixel sizes and auto, but send the exact value
    # configured by the cloud.
    if lowered in allowed_lookup:
        return allowed_lookup[lowered], allowed

    candidates = IMAGE_SIZE_ALIASES.get(lowered)
    if candidates:
        for candidate in candidates:
            if candidate.lower() in allowed_lookup:
                return allowed_lookup[candidate.lower()], allowed
        # If the endpoint is temporarily unavailable, or the model does not
        # publish a sizes list, use a conservative public default for common
        # ratios. A non-empty live sizes list is authoritative and rejects
        # aliases that cannot be mapped to it.
        if not allowed:
            return candidates[0], allowed or None

    if allowed:
        display = "、".join(allowed)
        raise ValueError(f"当前 {model_params.get('model', '该模型')} 不支持 {requested}。当前可用尺寸：{display}")
    return requested, None


def _validate_image_count(n: int) -> int:
    try:
        value = int(n)
    except (TypeError, ValueError) as exc:
        raise ValueError("n 必须是 1 到 4 之间的整数") from exc
    if not 1 <= value <= 4:
        raise ValueError("n 必须是 1 到 4 之间的整数")
    return value


def _collect_reference_images(
    reference_image_url: Optional[str],
    reference_image_path: Optional[str],
    reference_image_urls: Optional[list[str]],
    reference_image_paths: Optional[list[str]],
    max_images: int = MAX_REFERENCE_IMAGES,
) -> list[str]:
    """Translate MCP convenience inputs into the cloud public ``images`` list."""
    images: list[str] = []
    if reference_image_url and reference_image_url.strip():
        images.append(reference_image_url.strip())
    if reference_image_path and reference_image_path.strip():
        images.append(_image_to_data_uri(reference_image_path.strip()))
    for url in reference_image_urls or []:
        if url and url.strip():
            images.append(url.strip())
    for path in reference_image_paths or []:
        if path and path.strip():
            images.append(_image_to_data_uri(path.strip()))
    max_images = min(MAX_REFERENCE_IMAGES, max(1, int(max_images)))
    if len(images) > max_images:
        raise ValueError(f"最多支持 {max_images} 张参考图")
    return images


@mcp.tool()
async def image_generate(
    prompt: str,
    model: str = "gpt-image-2",
    size: str = "1024x1024",
    n: int = 1,
    reference_image_url: Optional[str] = None,
    reference_image_path: Optional[str] = None,
    reference_image_urls: Optional[list[str]] = None,
    reference_image_paths: Optional[list[str]] = None,
) -> str:
    """生成 AI 图片，支持最多 9 张 URL 或本地参考图片。

    参数：
    - prompt: 图片描述
    - model: 模型名称（默认 gpt-image-2，用 list_models 查看可用图片模型）
    - size: 图片尺寸（必须使用 list_models 返回的尺寸）
    - n: 生成数量（1-4）
    - reference_image_url / reference_image_path: 单张参考图，兼容旧调用方式
    - reference_image_urls: 多张参考图 URL 列表
    - reference_image_paths: 多张本地参考图路径列表，会自动转为 data URI
    """
    if not _load_token():
        return "未登录，请先使用 login(username, password) 登录。"

    try:
        model_params = await _get_image_model_params(model)
        normalized_size, _ = _normalize_image_size(size, model_params)
        image_count = _validate_image_count(n)
        max_images = (
            model_params.get("max_input_images")
            if model_params and model_params.get("max_input_images") is not None
            else MAX_REFERENCE_IMAGES
        )
        images = _collect_reference_images(
            reference_image_url,
            reference_image_path,
            reference_image_urls,
            reference_image_paths,
            max_images=max_images,
        )
        if images and model_params and model_params.get("supports_image_input") is False:
            return f"模型 {model} 不支持参考图输入。"
    except (FileNotFoundError, ValueError, TypeError) as exc:
        return str(exc)

    body = {
        "prompt": prompt,
        "size": normalized_size,
        "n": image_count,
        "response_format": "url",
        "model": model,
    }
    if images:
        # Image generation accepts the OpenAI-style images field;
        # reference_images is an upstream/provider-only field.
        body["images"] = images

    result = await _post_sse("/api/v1/images/generations", body)
    if result.get("error"):
        receipt = await _credit_receipt("image", model, outcome="failed")
        return f"生成失败: {result.get('detail', '未知错误')}\n{receipt}"

    data = result.get("data", [])
    if not data:
        receipt = await _credit_receipt("image", model, outcome="failed")
        return (
            f"未返回图片数据，原始响应: {json.dumps(result, ensure_ascii=False)[:300]}\n"
            f"{receipt}"
        )

    import base64 as b64mod
    from datetime import datetime

    output_dir = Path(__file__).parent / "output"
    output_dir.mkdir(exist_ok=True)

    outputs = []
    for i, item in enumerate(data):
        url = item.get("url", "")
        b64_data = item.get("b64_json", "")

        # 上游可能把 base64 放在 url 字段（data URI 格式）
        if url and url.startswith("data:"):
            # data:image/png;base64,iVBOR... → 提取 base64 部分
            if ";base64," in url:
                b64_data = url.split(";base64,", 1)[1]
                url = ""

        if url and not url.startswith("data:"):
            outputs.append(f"  {i+1}. {url}")
        elif b64_data:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"img_{timestamp}_{i+1}.png"
            filepath = output_dir / filename
            img_bytes = b64mod.b64decode(b64_data)
            filepath.write_bytes(img_bytes)
            abs_path = str(filepath.resolve())
            outputs.append(f"  {i+1}. 已保存到: {abs_path}")
        else:
            outputs.append(f"  {i+1}. [无法解析的图片数据]")

    receipt = await _credit_receipt("image", model, outcome="success")
    return f"生成完成！共 {len(data)} 张图片:\n" + "\n".join(outputs) + "\n" + receipt


@mcp.tool()
async def image_edit(
    image_path: str,
    prompt: str,
    model: str = "gpt-image-2",
    size: str = "1024x1024",
    n: int = 1,
) -> str:
    """编辑/修改本地图片（图生图）。基于已有图片进行修改、变体、风格转换等。

    参数：
    - image_path: 本地图片文件路径（如 "C:/Users/xxx/photo.png"）
    - prompt: 编辑指令（如 "把背景换成海边"、"转为水彩风格"）
    - model: 模型名称（默认 gpt-image-2）
    - size: 输出尺寸（gpt-image-2 支持任意 16 倍数分辨率）
    - n: 生成数量（1-4）
    """
    if not _load_token():
        return "未登录，请先使用 login(username, password) 登录。"

    try:
        model_params = await _get_image_model_params(model)
        normalized_size, _ = _normalize_image_size(size, model_params)
        image_count = _validate_image_count(n)
        if model_params and model_params.get("supports_image_input") is False:
            return f"模型 {model} 不支持参考图输入。"
        b64 = _image_to_base64(image_path)
    except (FileNotFoundError, ValueError, TypeError) as e:
        return str(e)

    body = {
        "prompt": prompt,
        "model": model,
        "size": normalized_size,
        "n": image_count,
        "response_format": "b64_json",
        "image": [b64],
    }

    result = await _post_sse("/api/v1/images/edits", body)
    if result.get("error"):
        receipt = await _credit_receipt("image", model, outcome="failed")
        return f"编辑失败: {result.get('detail', '未知错误')}\n{receipt}"

    data = result.get("data", [])
    if not data:
        receipt = await _credit_receipt("image", model, outcome="failed")
        return (
            f"编辑失败: 未返回图片数据。原始响应: {json.dumps(result, ensure_ascii=False)[:300]}\n"
            f"{receipt}"
        )

    import base64 as b64mod
    from datetime import datetime
    output_dir = Path(__file__).parent / "output"
    output_dir.mkdir(exist_ok=True)

    outputs = []
    for i, item in enumerate(data):
        b64_data = item.get("b64_json", "")
        url = item.get("url", "")
        if url and url.startswith("data:") and ";base64," in url:
            b64_data = url.split(";base64,", 1)[1]
        if b64_data:
            timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
            filename = f"edit_{timestamp}_{i+1}.png"
            filepath = output_dir / filename
            filepath.write_bytes(b64mod.b64decode(b64_data))
            outputs.append(f"  {i+1}. 已保存到: {filepath.resolve()}")
        elif url:
            outputs.append(f"  {i+1}. {url}")
        else:
            outputs.append(f"  {i+1}. [无法解析]")

    receipt = await _credit_receipt("image", model, outcome="success")
    return f"编辑完成！共 {len(data)} 张图片:\n" + "\n".join(outputs) + "\n" + receipt


# ──────────────────────── 视频分析 ────────────────────────


@mcp.tool()
async def video_analyze(video_url: str, prompt: str = "") -> str:
    """分析视频内容（使用 Gemini 多模态）。

    参数：
    - video_url: 视频文件 URL
    - prompt: 分析指令（如"提取口播文案"、"分析视频结构和分镜"）

    返回分析结果文本。
    """
    if not _load_token():
        return "未登录，请先使用 login(username, password) 登录。"

    # 通过 dispatch 获取 Gemini API Key
    dispatch_result = await _post("/api/dispatch/request", {"service": "analysis"})
    if dispatch_result.get("error"):
        return f"获取分析服务失败: {dispatch_result.get('detail', '未知错误')}"

    api_key = dispatch_result.get("api_key", "")
    base_url = dispatch_result.get("base_url", "").rstrip("/")
    model = dispatch_result.get("model", "gemini-2.0-flash")
    ticket = dispatch_result.get("ticket", "")
    path_template = dispatch_result.get("path_template", "/v1beta/models/{model}:generateContent")

    path = path_template.format(model=model)
    url = f"{base_url}{path}?key={api_key}"
    body = {
        "contents": [{
            "parts": [
                {"text": prompt or "请详细分析这个视频的内容、结构和口播文案"},
                {"file_data": {"file_uri": video_url, "mime_type": "video/mp4"}},
            ]
        }]
    }

    async with httpx.AsyncClient(timeout=REQUEST_TIMEOUT) as client:
        resp = await client.post(url, json=body)

    # 报告结果给云端；该接口返回最终退款/余额信息。
    report = await _post("/api/dispatch/report", {"ticket": ticket, "success": resp.status_code < 400})
    final_balance = report.get("credits_remaining", dispatch_result.get("credits_remaining"))
    if resp.status_code >= 400:
        receipt = await _credit_receipt(
            "analysis", model, credits_cost=dispatch_result.get("credits_cost"),
            credits_remaining=final_balance,
            refunded=report.get("credits_refunded", 0),
            outcome="refunded" if not report.get("error") else "unknown",
        )
        return f"分析失败 (HTTP {resp.status_code}): {resp.text[:300]}\n{receipt}"

    result = resp.json()
    candidates = result.get("candidates", [])
    texts = []
    for cand in candidates:
        parts = cand.get("content", {}).get("parts", [])
        for part in parts:
            if "text" in part:
                texts.append(part["text"])
    receipt = await _credit_receipt(
        "analysis", model, credits_cost=dispatch_result.get("credits_cost"),
        credits_remaining=final_balance,
        outcome="success" if not report.get("error") else "unknown",
    )
    if texts:
        return "\n".join(texts) + "\n" + receipt
    return f"未提取到文本，原始响应: {json.dumps(result, ensure_ascii=False)[:500]}\n{receipt}"


# ──────────────────────── 对话 ────────────────────────


@mcp.tool()
async def chat(message: str, model: str = "") -> str:
    """与 AI 对话（文案创作、仿写、润色等）。

    参数：
    - message: 对话内容
    - model: 模型（默认用系统配置的模型）
    """
    if not _load_token():
        return "未登录，请先使用 login(username, password) 登录。"

    body = {"messages": [{"role": "user", "content": message}], "stream": False}
    if model:
        body["model"] = model

    result = await _post("/api/v1/chat/completions", body)
    if result.get("error"):
        receipt = await _credit_receipt("chat", model, outcome="failed")
        return f"对话失败: {result.get('detail', '未知错误')}\n{receipt}"

    receipt = await _credit_receipt("chat", model, outcome="success")
    # OpenAI chat completions 格式
    choices = result.get("choices", [])
    if choices:
        return choices[0].get("message", {}).get("content", "") + "\n" + receipt
    return result.get("reply", json.dumps(result, ensure_ascii=False)[:500]) + "\n" + receipt


# ──────────────────────── 辅助工具 ────────────────────────


@mcp.tool()
async def list_models(service: str = "") -> str:
    """查询可用模型及其支持的参数（尺寸、时长、积分消耗等）。

    参数：
    - service: 可选，筛选服务类型（video/image/chat/analysis），留空返回全部
    """
    if not _load_token():
        return "未登录，请先使用 login(username, password) 登录。"

    # 同时请求模型列表和参数配置
    models_result = await _get("/api/models/available")
    params_result = await _get("/api/models/params")

    if isinstance(models_result, dict) and models_result.get("error"):
        return f"查询失败: {models_result.get('detail', '未知错误')}"

    if not isinstance(models_result, list):
        return f"响应格式异常: {json.dumps(models_result, ensure_ascii=False)[:300]}"

    # 构建参数索引
    params_map = {}
    if isinstance(params_result, list):
        for p in params_result:
            params_map[p.get("model", "")] = p

    lines = []
    for svc in models_result:
        svc_name = svc.get("service", "")
        if service and svc_name != service:
            continue
        models = svc.get("models", [])
        default = svc.get("default_model", "")
        lines.append(f"\n【{svc_name}】")
        for m in models:
            mark = " (默认)" if m == default else ""
            info = params_map.get(m, {})
            parts = [f"  - {m}{mark}"]
            cost = info.get("cost")
            if cost:
                parts.append(f"积分:{cost}")
            durations = info.get("durations")
            if durations:
                parts.append(f"时长:{'/'.join(str(d) for d in durations)}s")
            sizes = info.get("sizes")
            if sizes:
                parts.append(f"尺寸:{','.join(str(value) for value in sizes)}")
            if svc_name == "image":
                supports_input = info.get("supports_image_input")
                if supports_input is not None:
                    parts.append(f"支持参考图:{'是' if supports_input else '否'}")
                max_input_images = info.get("max_input_images")
                if max_input_images is not None:
                    parts.append(f"最大参考图:{max_input_images}")
            lines.append(" | ".join(parts))
    return "可用模型:" + "\n".join(lines)


@mcp.tool()
async def check_balance() -> str:
    """查询当前账户积分余额。"""
    if not _load_token():
        return "未登录，请先使用 login(username, password) 登录。"

    result = await _get("/api/auth/me")
    if isinstance(result, dict) and result.get("error"):
        return f"查询失败: {result.get('detail', '未知错误')}"

    balance = result.get("credits_balance", "未知")
    name = result.get("display_name") or result.get("username", "")
    return f"用户: {name}，积分余额: {balance}"


# ──────────────────────── 内容下载 ────────────────────────


MOBILE_UA = (
    "Mozilla/5.0 (iPhone; CPU iPhone OS 17_2 like Mac OS X) "
    "AppleWebKit/605.1.15 (KHTML, like Gecko) EdgiOS/121.0.2277.107 "
    "Version/17.0 Mobile/15E148 Safari/604.1"
)
DOWNLOADS_DIR = Path(__file__).parent / "downloads"


@mcp.tool()
async def download_video(url: str) -> str:
    """下载抖音/小红书视频（无水印）。

    参数：
    - url: 分享链接或包含链接的文本（支持抖音短链、小红书链接等）

    返回下载后的本地文件路径和视频信息。
    """
    import re
    from urllib.parse import urlparse, parse_qs

    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

    url_match = re.search(r'https?://[^\s]+', url)
    if not url_match:
        return "未找到有效链接"
    link = url_match.group(0)

    # 判断是否小红书
    is_xhs = any(k in link for k in ['xiaohongshu.com', 'xhslink.com', 'xhs.cn'])

    if is_xhs:
        return await _download_with_ytdlp(link)

    # 抖音：尝试主链路
    try:
        # 解析 video_id
        async with httpx.AsyncClient(follow_redirects=True, timeout=30) as client:
            resp = await client.get(link, headers={"User-Agent": MOBILE_UA})
            full_url = str(resp.url)

        parsed = urlparse(full_url)
        modal_id = parse_qs(parsed.query).get("modal_id", [None])[0]
        if modal_id and modal_id.isdigit():
            video_id = modal_id
        else:
            final_url = full_url.split("?")[0].strip("/")
            video_id = final_url.split("/")[-1]
            if not video_id.isdigit():
                match = re.search(r'/(?:video|note)/(\d+)', final_url)
                video_id = match.group(1) if match else None

        if not video_id:
            return await _download_with_ytdlp(link)

        # 获取视频信息
        share_url = f"https://www.iesdouyin.com/share/video/{video_id}"
        async with httpx.AsyncClient(timeout=30, follow_redirects=True) as client:
            resp = await client.get(share_url, headers={"User-Agent": MOBILE_UA})

        pattern = re.compile(r"window\._ROUTER_DATA\s*=\s*(.*?)</script>", re.DOTALL)
        m = pattern.search(resp.text)
        if not m:
            return await _download_with_ytdlp(link)

        router_data = json.loads(m.group(1).strip())
        loader = router_data.get("loaderData", {})
        video_info_res = None
        for key in ("video_(id)/page", "note_(id)/page"):
            if key in loader:
                video_info_res = loader[key].get("videoInfoRes")
                break
        if not video_info_res:
            return await _download_with_ytdlp(link)

        items = video_info_res.get("item_list", [])
        if not items:
            return await _download_with_ytdlp(link)

        item = items[0]
        video_data = item.get("video", {})
        play_addr = video_data.get("play_addr", {})
        url_list = play_addr.get("url_list", [])
        video_url = url_list[0].replace("playwm", "play") if url_list else None

        if not video_url:
            return await _download_with_ytdlp(link)

        # 下载
        filepath = DOWNLOADS_DIR / f"{video_id}.mp4"
        if not filepath.exists():
            async with httpx.AsyncClient(follow_redirects=True, timeout=600) as client:
                async with client.stream("GET", video_url, headers={"User-Agent": MOBILE_UA}) as resp:
                    resp.raise_for_status()
                    with open(filepath, "wb") as f:
                        async for chunk in resp.aiter_bytes(chunk_size=256 * 1024):
                            f.write(chunk)

        title = item.get("desc", "")
        author = item.get("author", {}).get("nickname", "")
        duration = video_data.get("duration", 0) // 1000
        size_mb = filepath.stat().st_size / (1024 * 1024)

        return (
            f"下载完成！\n"
            f"标题: {title}\n"
            f"作者: {author}\n"
            f"时长: {duration}秒\n"
            f"大小: {size_mb:.1f}MB\n"
            f"文件: {filepath.resolve()}"
        )

    except Exception as e:
        return await _download_with_ytdlp(link)


async def _download_with_ytdlp(url: str) -> str:
    """yt-dlp 兜底下载"""
    import asyncio

    DOWNLOADS_DIR.mkdir(parents=True, exist_ok=True)

    def _run():
        import yt_dlp
        ydl_opts = {
            "outtmpl": str(DOWNLOADS_DIR / "%(id)s.%(ext)s"),
            "noplaylist": True,
            "quiet": True,
            "no_warnings": True,
            "format": "best[ext=mp4]/best",
            "http_headers": {"User-Agent": MOBILE_UA},
        }
        # 尝试多种浏览器 cookie
        for browser in [None, "edge", "chrome", "firefox"]:
            opts = dict(ydl_opts)
            if browser:
                opts["cookiesfrombrowser"] = (browser,)
            try:
                with yt_dlp.YoutubeDL(opts) as ydl:
                    info = ydl.extract_info(url, download=True)
                    filepath = Path(ydl.prepare_filename(info))
                    return info, filepath
            except Exception:
                continue
        raise ValueError("所有下载方式均失败")

    try:
        info, filepath = await asyncio.to_thread(_run)
    except Exception as e:
        return f"下载失败: {e}"

    if not filepath.exists():
        return "下载失败：未找到输出文件"

    title = info.get("title", filepath.stem)
    author = info.get("uploader", "")
    duration = int(info.get("duration", 0))
    size_mb = filepath.stat().st_size / (1024 * 1024)

    return (
        f"下载完成！\n"
        f"标题: {title}\n"
        f"作者: {author}\n"
        f"时长: {duration}秒\n"
        f"大小: {size_mb:.1f}MB\n"
        f"文件: {filepath.resolve()}"
    )


# ──────────────────────── 启动 ────────────────────────

if __name__ == "__main__":
    if not CLOUD_BASE_URL:
        print("错误: 请设置环境变量 CLOUD_BASE_URL")
        exit(1)
    mcp.run(transport="stdio")
