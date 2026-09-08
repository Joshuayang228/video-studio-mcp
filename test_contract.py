"""Offline contract tests for the Video Studio MCP adapter.

These tests do not call the cloud service or consume credits. They verify that
MCP convenience arguments are translated to the current public API fields.
"""
import asyncio
import os
import sys

os.environ.setdefault("CLOUD_BASE_URL", "http://127.0.0.1:9")
sys.path.insert(0, str(__import__("pathlib").Path(__file__).parent))
import server  # noqa: E402


async def main():
    original_token = server._load_token
    original_post = server._post
    original_sse = server._post_sse
    original_get = server._get
    server._load_token = lambda: "offline-test-token"
    calls = []

    async def fake_post(path, body):
        calls.append((path, body))
        return {"id": "video-test-id", "status": "queued"}

    async def fake_sse(path, body):
        calls.append((path, body))
        return {"data": [{"url": "https://cdn.example/image.png"}]}

    async def fake_get(path):
        if path == "/api/mcp/version":
            return {
                "latest_version": "0.2.0",
                "minimum_version": "0.1.0",
                "update_url": "https://example.com/releases",
                "release_notes": "test",
            }
        if path == "/api/models/params":
            return [{
                "service": "image",
                "model": "gpt-image-2",
                "cost": 20,
                "sizes": [
                    "1024x1024", "1536x1024", "1024x1536", "1792x1024",
                    "1024x1792", "2048x2048", "2048x1152", "1152x2048",
                    "2560x1440", "1440x2560", "auto",
                ],
                "supports_image_input": True,
                "max_input_images": 9,
            }]
        if path == "/api/credits/costs":
            return {"list": [{"service": "image", "model": "gpt-image-2", "cost": 20}], "image": 20}
        if path == "/api/credits/balance":
            return {"credits_balance": 80}
        return {}

    server._post = fake_post
    server._post_sse = fake_sse
    server._get = fake_get
    try:
        assert server._headers()["X-Client-Source"] == "mcp"
        assert server._headers()["X-MCP-Version"] == server.MCP_VERSION
        update_result = await server.check_mcp_update()
        assert "已是最新版本" in update_result
        video_result = await server.video_create(
            "test prompt",
            model="veo3.1",
            seconds=8,
            size="1080x1920",
            reference_image_url="https://example.com/ref.png",
        )
        assert "计费回执" in video_result
        path, body = calls.pop()
        assert path == "/api/v1/videos"
        assert body["input_reference"] == {"image_url": "https://example.com/ref.png"}
        assert "reference_image_url" not in body
        assert "reference_images" not in body

        image_result = await server.image_generate(
            "test prompt",
            model="gpt-image-2",
            reference_image_url="https://example.com/ref.png",
            reference_image_urls=[f"https://example.com/ref-{i}.png" for i in range(2, 10)],
        )
        assert "计费回执" in image_result
        assert "当前余额=80积分" in image_result
        path, body = calls.pop()
        assert path == "/api/v1/images/generations"
        assert body["images"] == ["https://example.com/ref.png"] + [
            f"https://example.com/ref-{i}.png" for i in range(2, 10)
        ]
        assert len(body["images"]) == 9
        assert "reference_images" not in body

        ratio_result = await server.image_generate(
            "test prompt",
            model="gpt-image-2",
            size="16:9",
        )
        assert "计费回执" in ratio_result
        path, body = calls.pop()
        assert body["size"] == "2048x1152"

        auto_result = await server.image_generate(
            "test prompt",
            model="gpt-image-2",
            size="auto",
        )
        assert "计费回执" in auto_result
        path, body = calls.pop()
        assert body["size"] == "auto"

        arbitrary_result = await server.image_generate(
            "test prompt",
            model="gpt-image-2",
            size="1008x3040",
        )
        assert "计费回执" in arbitrary_result
        path, body = calls.pop()
        assert body["size"] == "1008x3040"

        unsupported = await server.image_generate(
            "test prompt",
            model="gpt-image-2",
            size="1001x1008",
        )
        assert "16 的倍数" in unsupported
        assert not calls

        unsupported_alias = await server.image_generate(
            "test prompt",
            model="gpt-image-2",
            size="4K",
        )
        assert "宽x高像素" in unsupported_alias
        assert not calls

        too_many = await server.image_generate(
            "test prompt",
            reference_image_urls=[f"https://example.com/{i}.png" for i in range(10)],
        )
        assert "最多支持 9 张参考图" in too_many
        assert not calls

        # Local image preparation is bounded and preserves transparency.
        from PIL import Image
        import base64
        import tempfile
        with tempfile.TemporaryDirectory() as temp_dir:
            image_path = __import__("pathlib").Path(temp_dir) / "transparent.png"
            transparent = Image.new("RGBA", (5000, 5000), (255, 0, 0, 0))
            transparent.save(image_path, format="PNG")
            uri = server._image_to_data_uri(str(image_path))
            assert uri.startswith("data:image/png;base64,")
            prepared = base64.b64decode(uri.split(",", 1)[1])
            assert len(prepared) <= server.MAX_LOCAL_REFERENCE_IMAGE_BYTES
            with Image.open(__import__("io").BytesIO(prepared)) as roundtrip:
                assert roundtrip.mode == "RGBA"
                assert max(roundtrip.size) <= server.MAX_LOCAL_REFERENCE_IMAGE_DIMENSION

        print("contract_mapping: PASS")
    finally:
        server._load_token = original_token
        server._post = original_post
        server._post_sse = original_sse
        server._get = original_get


if __name__ == "__main__":
    asyncio.run(main())
