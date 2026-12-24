"""Centralized MySQL metadata table for uploaded Cloudinary & local media assets."""
from sqlalchemy import Index, Integer, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin


class MediaAsset(Base, TimestampMixin):
    __tablename__ = "media_assets"
    __table_args__ = (
        Index("ix_media_assets_entity", "entity_type", "entity_id"),
    )

    id: Mapped[int] = mapped_column(primary_key=True)
    public_id: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    secure_url: Mapped[str] = mapped_column(String(500))
    folder: Mapped[str] = mapped_column(String(100), default="roamy-vibes/general", index=True)
    category: Mapped[str] = mapped_column(String(60), default="general", index=True)
    resource_type: Mapped[str] = mapped_column(String(30), default="image")
    format: Mapped[str | None] = mapped_column(String(20), nullable=True)
    width: Mapped[int | None] = mapped_column(Integer, nullable=True)
    height: Mapped[int | None] = mapped_column(Integer, nullable=True)
    bytes: Mapped[int | None] = mapped_column(Integer, nullable=True)
    original_filename: Mapped[str | None] = mapped_column(String(255), nullable=True)
    entity_type: Mapped[str | None] = mapped_column(String(50), nullable=True)
    entity_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    storage: Mapped[str] = mapped_column(String(30), default="cloudinary")
