"""
Service for Group Tours Page Settings.
Handles:
- Live vs Draft state
- Versioning & Publishing
- Discarding drafts
- History & Version restoration
- Integration with public /group-tours/config
"""
from datetime import datetime, timezone
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.exceptions.errors import NotFoundError, BadRequestError
from app.models.group_tour import GroupTourPageSetting
from app.services.group_tours_cache import invalidate_config_cache
from app.services.group_tours_seed import (
    DEFAULT_CONTENT,
    DEFAULT_FILTERS,
    DEFAULT_DISPLAY,
    DEFAULT_SEO,
)


class GroupTourPageSettingsService:
    def __init__(self, db: Session):
        self.db = db

    def get_live_setting(self) -> GroupTourPageSetting:
        stmt = select(GroupTourPageSetting).where(GroupTourPageSetting.is_live.is_(True))
        setting = self.db.scalars(stmt).first()
        if not setting:
            setting = GroupTourPageSetting(
                is_live=True,
                is_draft=False,
                version=1,
                content=DEFAULT_CONTENT,
                filters=DEFAULT_FILTERS,
                display=DEFAULT_DISPLAY,
                seo=DEFAULT_SEO,
                published_at=datetime.now(timezone.utc),
                change_summary="Initial system configuration",
            )
            self.db.add(setting)
            self.db.commit()
            self.db.refresh(setting)
        return setting

    def get_draft_setting(self) -> GroupTourPageSetting:
        stmt = select(GroupTourPageSetting).where(GroupTourPageSetting.is_draft.is_(True))
        setting = self.db.scalars(stmt).first()
        if not setting:
            live = self.get_live_setting()
            setting = GroupTourPageSetting(
                is_live=False,
                is_draft=True,
                version=live.version,
                content=dict(live.content),
                filters=dict(live.filters),
                display=dict(live.display),
                seo=dict(live.seo),
                change_summary="Initial draft",
            )
            self.db.add(setting)
            self.db.commit()
            self.db.refresh(setting)
        return setting

    def get_admin_settings_view(self) -> dict:
        live = self.get_live_setting()
        draft = self.get_draft_setting()
        return {
            "live": {
                "id": live.id,
                "version": live.version,
                "content": live.content,
                "filters": live.filters,
                "display": live.display,
                "seo": live.seo,
                "published_at": live.published_at.isoformat() if live.published_at else None,
                "updated_by": live.updated_by.name if live.updated_by else None,
                "change_summary": live.change_summary,
            },
            "draft": {
                "id": draft.id,
                "version": draft.version,
                "content": draft.content,
                "filters": draft.filters,
                "display": draft.display,
                "seo": draft.seo,
                "updated_at": draft.updated_at.isoformat() if draft.updated_at else None,
                "updated_by": draft.updated_by.name if draft.updated_by else None,
                "change_summary": draft.change_summary,
            },
            "has_draft": (
                draft.content != live.content
                or draft.filters != live.filters
                or draft.display != live.display
                or draft.seo != live.seo
            ),
        }

    def save_draft(
        self,
        content: dict,
        filters: dict,
        display: dict,
        seo: dict,
        user_id: int | None = None,
        summary: str | None = None,
    ) -> dict:
        draft = self.get_draft_setting()
        draft.content = content
        draft.filters = filters
        draft.display = display
        draft.seo = seo
        draft.updated_by_id = user_id
        draft.change_summary = summary or "Updated draft changes"
        self.db.commit()
        self.db.refresh(draft)
        return self.get_admin_settings_view()

    def publish_draft(self, user_id: int | None = None, summary: str | None = None) -> dict:
        live = self.get_live_setting()
        draft = self.get_draft_setting()
        now = datetime.now(timezone.utc)

        # 1. Archive current live version into history
        history_entry = GroupTourPageSetting(
            is_live=False,
            is_draft=False,
            version=live.version,
            content=dict(live.content),
            filters=dict(live.filters),
            display=dict(live.display),
            seo=dict(live.seo),
            published_at=live.published_at or now,
            updated_by_id=live.updated_by_id,
            change_summary=live.change_summary or f"Version {live.version} archive",
        )
        self.db.add(history_entry)

        # 2. Update live version with draft payload
        new_version = live.version + 1
        live.version = new_version
        live.content = dict(draft.content)
        live.filters = dict(draft.filters)
        live.display = dict(draft.display)
        live.seo = dict(draft.seo)
        live.published_at = now
        live.updated_by_id = user_id
        live.change_summary = summary or f"Published version {new_version}"

        # 3. Keep draft in sync with newly published live
        draft.version = new_version
        draft.updated_by_id = user_id
        draft.change_summary = "Synced with published live"

        self.db.commit()
        invalidate_config_cache()
        return self.get_admin_settings_view()

    def discard_draft(self, user_id: int | None = None) -> dict:
        live = self.get_live_setting()
        draft = self.get_draft_setting()
        draft.content = dict(live.content)
        draft.filters = dict(live.filters)
        draft.display = dict(live.display)
        draft.seo = dict(live.seo)
        draft.updated_by_id = user_id
        draft.change_summary = "Discarded draft changes"
        self.db.commit()
        return self.get_admin_settings_view()

    def get_history(self) -> list[dict]:
        stmt = (
            select(GroupTourPageSetting)
            .where(GroupTourPageSetting.is_live.is_(False), GroupTourPageSetting.is_draft.is_(False))
            .order_by(GroupTourPageSetting.id.desc())
        )
        records = self.db.scalars(stmt).all()
        return [
            {
                "id": r.id,
                "version": r.version,
                "published_at": r.published_at.isoformat() if r.published_at else (r.created_at.isoformat() if r.created_at else None),
                "updated_by": r.updated_by.name if r.updated_by else "Admin",
                "change_summary": r.change_summary or f"Version {r.version}",
                "content": r.content,
                "filters": r.filters,
                "display": r.display,
                "seo": r.seo,
            }
            for r in records
        ]

    def restore_version(self, history_id: int, user_id: int | None = None, publish_immediately: bool = False) -> dict:
        history = self.db.get(GroupTourPageSetting, history_id)
        if not history:
            raise NotFoundError(f"Historical setting version {history_id} not found")

        draft = self.get_draft_setting()
        draft.content = dict(history.content)
        draft.filters = dict(history.filters)
        draft.display = dict(history.display)
        draft.seo = dict(history.seo)
        draft.updated_by_id = user_id
        draft.change_summary = f"Restored from version {history.version}"
        self.db.commit()

        if publish_immediately:
            return self.publish_draft(user_id=user_id, summary=f"Restored and published version {history.version}")

        return self.get_admin_settings_view()

    def get_effective_setting(self, preview: bool = False, is_staff: bool = False) -> GroupTourPageSetting:
        if preview and is_staff:
            return self.get_draft_setting()
        return self.get_live_setting()
