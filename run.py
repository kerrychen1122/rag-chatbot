"""Start the whole service with one command:  python run.py"""

import uvicorn

from app import config

if __name__ == "__main__":
    print(f"Open http://{config.HOST}:{config.PORT} in your browser")
    uvicorn.run("app.main:app", host=config.HOST, port=config.PORT)
