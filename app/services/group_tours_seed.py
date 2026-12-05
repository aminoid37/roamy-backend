"""Starter seed data for GA1 Group Tours module."""
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.group_tour import BadgeLabel, Language, TourTag, GroupTourPageSetting

STARTER_LANGUAGES = [
    {"code": "en", "name": "English", "native_name": "English", "active": True, "sort_order": 1},
    {"code": "ta", "name": "Tamil", "native_name": "தமிழ்", "active": True, "sort_order": 2},
    {"code": "hi", "name": "Hindi", "native_name": "हिंदी", "active": True, "sort_order": 3},
    {"code": "te", "name": "Telugu", "native_name": "తెలుగు", "active": True, "sort_order": 4},
    {"code": "ml", "name": "Malayalam", "native_name": "മലയാളം", "active": True, "sort_order": 5},
    {"code": "kn", "name": "Kannada", "native_name": "ಕನ್ನಡ", "active": True, "sort_order": 6},
]

STARTER_TAGS = [
    {
        "slug": "women_only",
        "labels": {"en": "Women only", "ta": "பெண்கள் மட்டும்", "hi": "केवल महिलाएँ"},
        "colour": "#ec4899",
        "icon": "female",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 1,
        "active": True,
    },
    {
        "slug": "family",
        "labels": {"en": "Family", "ta": "குடும்பம்", "hi": "परिवार"},
        "colour": "#3b82f6",
        "icon": "users",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 2,
        "active": True,
    },
    {
        "slug": "seniors",
        "labels": {"en": "Seniors", "ta": "மூத்த குடிமக்கள்", "hi": "वरिष्ठ नागरिक"},
        "colour": "#8b5cf6",
        "icon": "heart",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 3,
        "active": True,
    },
    {
        "slug": "students",
        "labels": {"en": "Students", "ta": "மாணவர்கள்", "hi": "छात्र"},
        "colour": "#10b981",
        "icon": "academic-cap",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 4,
        "active": True,
    },
    {
        "slug": "premium",
        "labels": {"en": "Premium", "ta": "பிரீமியம்", "hi": "प्रीमियम"},
        "colour": "#f59e0b",
        "icon": "sparkles",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 5,
        "active": True,
    },
    {
        "slug": "honeymoon",
        "labels": {"en": "Honeymoon", "ta": "தேனிலவு", "hi": "हनीमून"},
        "colour": "#f43f5e",
        "icon": "heart",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 6,
        "active": True,
    },
    {
        "slug": "adventure",
        "labels": {"en": "Adventure", "ta": "சாகசம்", "hi": "रोमांच"},
        "colour": "#14b8a6",
        "icon": "fire",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 7,
        "active": True,
    },
]

STARTER_BADGE_LABELS = [
    {
        "key": "early_bird",
        "labels": {"en": "Early bird", "ta": "முன்பதிவு சலுகை", "hi": "अर्ली बर्ड"},
        "colour": "#8b5cf6",
        "enabled": True,
    },
    {
        "key": "guaranteed",
        "labels": {"en": "Guaranteed departure", "ta": "உறுதிப்படுத்தப்பட்ட பயணம்", "hi": "निश्चित प्रस्थान"},
        "colour": "#10b981",
        "enabled": True,
    },
    {
        "key": "few_seats",
        "labels": {"en": "Few seats left", "ta": "சில இடங்களே உள்ளன", "hi": "कुछ सीटें बची हैं"},
        "colour": "#f59e0b",
        "enabled": True,
    },
    {
        "key": "sold_out",
        "labels": {"en": "Sold out", "ta": "முழுமையாக நிரம்பியது", "hi": "सीटें समाप्त"},
        "colour": "#64748b",
        "enabled": True,
    },
    {
        "key": "fast_filling",
        "labels": {"en": "Fast filling", "ta": "விரைவாக நிரம்புகிறது", "hi": "तेजी से भर रहा है"},
        "colour": "#ef4444",
        "enabled": True,
    },
]


DEFAULT_CONTENT = {
    "hero_title": {
        "en": "Group tours with fixed dates",
        "ta": "நிலையான தேதிகளுடன் குழுப் பயணங்கள்",
        "hi": "निश्चित तिथियों के साथ समूह यात्राएं",
    },
    "hero_subtext": {
        "en": "Guaranteed departures, verified tour leaders, and transparent seat availability.",
        "ta": "உறுதிசெய்யப்பட்ட புறப்பாடுகள், சரிபார்க்கப்பட்ட சுற்றுலாத் தலைவர்கள் மற்றும் வெளிப்படையான இருக்கை விவரங்கள்.",
        "hi": "गारंटीड प्रस्थान, सत्यापित टूर लीडर और पारदर्शी सीट उपलब्धता।",
    },
    "hero_image": "https://images.unsplash.com/photo-1469854523086-cc02fe5d8800?auto=format&fit=crop&w=1600&q=80",
    "search_placeholder": {
        "en": "Search destination, city, or tour name...",
        "ta": "இலக்கு, நகரம் அல்லது சுற்றுலா பெயரைத் தேடுங்கள்...",
        "hi": "गंतव्य, शहर या दौरे का नाम खोजें...",
    },
    "empty_state_texts": {
        "filtered_title": {
            "en": "No departures match your filters",
            "ta": "உங்கள் வடிகட்டல்களுக்கு பொருந்தும் புறப்பாடுகள் எதுவும் இல்லை",
            "hi": "आपके फिल्टर से मेल खाने वाला कोई प्रस्थान नहीं मिला",
        },
        "filtered_description": {
            "en": "Try clearing or relaxing some filters to see upcoming group tours.",
            "ta": "வரவிருக்கும் குழுப் பயணங்களைக் காண சில வடிகட்டிகளை மாற்றவும்.",
            "hi": "आगामी समूह यात्राओं को देखने के लिए कुछ फ़िल्टर साफ़ करें।",
        },
        "all_title": {
            "en": "No group departures scheduled yet",
            "ta": "குழுப் பயணங்கள் இன்னும் திட்டமிடப்படவில்லை",
            "hi": "अभी तक कोई समूह प्रस्थान निर्धारित नहीं है",
        },
        "all_description": {
            "en": "We are planning exciting group tours soon. Register to get notified or request a private group.",
            "ta": "விரைவில் அற்புதமான குழுப் பயணங்களை திட்டமிடுகிறோம்.",
            "hi": "हम जल्द ही रोमांचक समूह दौरों की योजना बना रहे हैं।",
        },
    },
    "cant_find_date": {
        "heading": {
            "en": "Can't find your dates? Request a private group",
            "ta": "உங்கள் தேதிகள் கிடைக்கவில்லையா? தனிப்பட்ட குழுவை கோருங்கள்",
            "hi": "अपनी तारीखें नहीं मिल रहीं? एक निजी समूह का अनुरोध करें",
        },
        "subtext": {
            "en": "Traveling with family or colleagues? We create custom group itineraries from 8+ passengers.",
            "ta": "குடும்பத்துடன் அல்லது நண்பர்களுடன் பயணிக்கிறீர்களா? தனிப்பயன் பயணங்களை உருவாக்குகிறோம்.",
            "hi": "परिवार या दोस्तों के साथ यात्रा कर रहे हैं? हम कस्टम यात्रा कार्यक्रम बनाते हैं।",
        },
        "button_label": {
            "en": "Request a private group",
            "ta": "தனிப்பட்ட குழுவை கோருங்கள்",
            "hi": "एक निजी समूह का अनुरोध करें",
        },
    },
    "whatsapp": {
        "number": "919876543210",
        "message": {
            "en": "Hi Roamy Vibes, I'm planning a group trip and would like more details.",
            "ta": "வணக்கம் ரோமி வைப்ஸ், நான் ஒரு குழுப் பயணத்தைத் திட்டமிடுகிறேன், மேலும் விவரங்களை அறிய விரும்புகிறேன்.",
            "hi": "नमस्ते रोमी वाइब्स, मैं एक समूह यात्रा की योजना बना रहा हूं और विवरण जानना चाहता हूं।",
        },
    },
}

DEFAULT_FILTERS = {
    "filters_list": [
        {"key": "month", "label": "Month", "enabled": True, "order": 1},
        {"key": "departure_city", "label": "Departure City", "enabled": True, "order": 2},
        {"key": "destination", "label": "Destination", "enabled": True, "order": 3},
        {"key": "budget", "label": "Budget", "enabled": True, "order": 4},
        {"key": "duration", "label": "Duration (Days)", "enabled": True, "order": 5},
        {"key": "tags", "label": "Tour Tags", "enabled": True, "order": 6},
        {"key": "leader_language", "label": "Tour Leader Language", "enabled": True, "order": 7},
        {"key": "guaranteed_only", "label": "Guaranteed Departures Only", "enabled": True, "order": 8},
        {"key": "available_only", "label": "Seats Available Only", "enabled": True, "order": 9},
    ],
    "budget_slider": {
        "min": 5000,
        "max": 100000,
        "step": 2500,
    },
    "duration_options": [
        {"label": "1 - 3 days", "value": "3"},
        {"label": "4 - 7 days", "value": "7"},
        {"label": "8+ days", "value": "8"},
    ],
}

DEFAULT_DISPLAY = {
    "show_tour_leader": True,
    "show_seats_bar": True,
    "show_early_bird_price": True,
    "show_sold_out": True,
    "default_view": "cards",
    "default_sort": "date",
    "page_size": 9,
    "hold_hours": 24,
    "max_seats_per_hold": 6,
    "sales_cutoff_days": 2,
    "few_seats_threshold": 5,
    "seats_bar_amber_percent": 40,
    "seats_bar_red_percent": 20,
}

DEFAULT_SEO = {
    "title": {
        "en": "Fixed Date Group Tours & Guaranteed Departures | Roamy Vibes",
        "ta": "நிலையான தேதிகளுடன் குழுப் பயணங்கள் & உறுதிசெய்யப்பட்ட புறப்பாடுகள் | ரோமி வைப்ஸ்",
        "hi": "निश्चित तिथि समूह पर्यटन और गारंटीड प्रस्थान | रोमी वाइब्स",
    },
    "description": {
        "en": "Discover fixed-departure small and family group tours across India and international destinations with verified tour leaders.",
        "ta": "இந்தியா மற்றும் சர்வதேச இடங்களுக்கான சரிபார்க்கப்பட்ட சுற்றுலாத் தலைவர்களுடன் கூடிய குழுப் பயணங்கள்.",
        "hi": "सत्यापित टूर लीडर्स के साथ भारत और अंतरराष्ट्रीय स्थलों के लिए समूह पर्यटन की खोज करें।",
    },
    "image": "https://images.unsplash.com/photo-1469854523086-cc02fe5d8800?auto=format&fit=crop&w=1200&q=80",
}


def seed_group_tours_starters(db: Session):
    """Seed starter rows only if tables are empty."""
    # 1. Languages
    has_languages = db.scalars(select(Language)).first() is not None
    if not has_languages:
        for item in STARTER_LANGUAGES:
            db.add(Language(**item))

    # 2. Tour Tags
    has_tags = db.scalars(select(TourTag)).first() is not None
    if not has_tags:
        for item in STARTER_TAGS:
            db.add(TourTag(**item))

    # 3. Badge Labels
    has_badges = db.scalars(select(BadgeLabel)).first() is not None
    if not has_badges:
        for item in STARTER_BADGE_LABELS:
            db.add(BadgeLabel(**item))

    # 4. Group Tour Page Settings (Live & Draft)
    has_page_settings = db.scalars(select(GroupTourPageSetting)).first() is not None
    if not has_page_settings:
        from datetime import datetime, timezone
        live_setting = GroupTourPageSetting(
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
        draft_setting = GroupTourPageSetting(
            is_live=False,
            is_draft=True,
            version=1,
            content=DEFAULT_CONTENT,
            filters=DEFAULT_FILTERS,
            display=DEFAULT_DISPLAY,
            seo=DEFAULT_SEO,
            published_at=None,
            change_summary="Initial draft",
        )
        db.add(live_setting)
        db.add(draft_setting)

    db.commit()
