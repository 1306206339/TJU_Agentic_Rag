from fastapi import FastAPI

from app.api.routes import router
from app.market.routes import router as market_router
from app.core.config import get_settings
from app.core.database import Base, engine
from app.core.logging import setup_logging

setup_logging()
settings = get_settings()

Base.metadata.create_all(bind=engine)

app = FastAPI(title=settings.app_name)
app.include_router(router, prefix=settings.api_v1_prefix)
app.include_router(market_router, prefix=settings.api_v1_prefix)
