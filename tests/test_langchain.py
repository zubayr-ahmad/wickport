import httpx
from langchain_ollama import ChatOllama


def test_existing_chatollama_client_can_invoke_gateway(client, credentials):
    class GatewayTransport(httpx.BaseTransport):
        def handle_request(self, request):
            response = client.request(
                request.method,
                request.url.path,
                headers=dict(request.headers),
                content=request.read(),
            )
            return httpx.Response(
                response.status_code,
                headers=response.headers,
                content=response.content,
                request=request,
            )

    model = ChatOllama(
        model="qwen2.5:3b",
        base_url="http://gateway",
        client_kwargs={
            "headers": {"Authorization": f"Bearer {credentials[2]}"},
            "transport": GatewayTransport(),
        },
    )
    result = model.invoke("hello")
    assert result.content == "Hello world"
    assert result.usage_metadata["input_tokens"] == 20
    assert result.usage_metadata["output_tokens"] == 5
