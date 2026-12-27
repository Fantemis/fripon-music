import os
import uvicorn

if __name__ == "__main__":
    uvicorn.run("stemlab.server:app", host="127.0.0.1", proxy_headers=False, access_log=False, port=int(os.environ.get("STEMLAB_PORT", "8765")))
