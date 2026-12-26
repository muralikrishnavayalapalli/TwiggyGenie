from fastapi.testclient import TestClient

from app.main import app

client = TestClient(app)


def test_mcp_lists_eight_typed_tools():
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
    assert response.status_code == 200
    tools = response.json()["result"]["tools"]
    assert len(tools) == 8
    assert all(tool["inputSchema"]["type"] == "object" for tool in tools)
    assert all(tool["inputSchema"]["required"] for tool in tools)


def test_mcp_unknown_method_has_clear_error_code():
    response = client.post("/mcp", json={"jsonrpc": "2.0", "id": 2, "method": "unknown"})
    assert response.json()["error"]["message"] == "METHOD_NOT_FOUND"
