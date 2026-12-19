"""Start the whole service with one command:  python run.py"""

import uvicorn

from app import config

if __name__ == "__main__":
    print(f"Open http://{config.HOST}:{config.PORT} in your browser")
    # access_log=False: app/requestlog.py writes one line per request, with its request id.
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT, access_log=False)
