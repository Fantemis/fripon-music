"""Loopback-only test harness; never part of a production launch or demo."""
import uvicorn
from stemlab.server import create_app
from auth_fixture import MOCK_CLIENT, owner_lookup
from test_api import fake_engine

if __name__ == "__main__":
    app = create_app(separator=fake_engine, github_lookup=owner_lookup, **MOCK_CLIENT)
    uvicorn.run(app, host="127.0.0.1", port=8765, proxy_headers=False, access_log=False)
