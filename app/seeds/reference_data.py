"""
Authoritative master/reference seed data extracted from local MySQL `roamy_vibes`.
Separated from Alembic schema migrations and Phase 5 business-content imports.
"""

PACKAGE_CATEGORIES_SEED = [
    {
        "name": "Spiritual",
        "slug": "spiritual",
        "description": "Sacred pilgrimages, holy ghats, temple architectures, and divine retreats across India.",
        "status": "ACTIVE",
        "display_order": 1,
    },
    {
        "name": "Domestic Adventure",
        "slug": "domestic",
        "description": "High mountain treks, thrilling valleys, river rafting, and expedition tours across India.",
        "status": "ACTIVE",
        "display_order": 2,
    },
    {
        "name": "Friends Holiday",
        "slug": "friends",
        "description": "Beach getaways, clubbing, group adventures, and scenic road trips with friends.",
        "status": "ACTIVE",
        "display_order": 3,
    },
    {
        "name": "Couple & Honeymoon",
        "slug": "couple",
        "description": "Romantic island resorts, private beach villas, misty tea hill retreats, and candlelit escapes.",
        "status": "ACTIVE",
        "display_order": 4,
    },
    {
        "name": "Family Holiday",
        "slug": "family",
        "description": "Heritage royal palaces, serene backwaters, cultural tours, and all-inclusive family journeys.",
        "status": "ACTIVE",
        "display_order": 5,
    },
    {
        "name": "International",
        "slug": "international",
        "description": "Globetrotting wonders across Asia, Europe, Middle East, and beyond.",
        "status": "ACTIVE",
        "display_order": 6,
    },
    {
        "name": "Luxury Wellness & Spa",
        "slug": "luxury-wellness",
        "description": "Updated ayurveda and yoga retreats",
        "status": "ACTIVE",
        "display_order": 8,
    },
]

LANGUAGES_SEED = [
    {"code": "en", "name": "English", "native_name": "English", "active": True, "sort_order": 1},
    {"code": "ta", "name": "Tamil", "native_name": "தமிழ்", "active": True, "sort_order": 2},
    {"code": "hi", "name": "Hindi", "native_name": "हिंदी", "active": True, "sort_order": 3},
    {"code": "te", "name": "Telugu", "native_name": "తెలుగు", "active": True, "sort_order": 4},
    {"code": "ml", "name": "Malayalam", "native_name": "മലയാളം", "active": True, "sort_order": 5},
    {"code": "kn", "name": "Kannada", "native_name": "ಕನ್ನಡ", "active": True, "sort_order": 6},
    {"code": "bn", "name": "Bengali", "native_name": "বাংলা", "active": True, "sort_order": 0},
]

TOUR_TAGS_SEED = [
    {
        "slug": "women_only",
        "labels": {"en": "Women only", "hi": "केवल महिलाएँ", "ta": "பெண்கள் மட்டும்"},
        "colour": "#ec4899",
        "icon": "female",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 1,
        "active": True,
    },
    {
        "slug": "family",
        "labels": {"en": "Family", "hi": "परिवार", "ta": "குடும்பம்"},
        "colour": "#3b82f6",
        "icon": "users",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 2,
        "active": True,
    },
    {
        "slug": "seniors",
        "labels": {"en": "Seniors", "hi": "वरिष्ठ नागरिक", "ta": "மூத்த குடிமக்கள்"},
        "colour": "#8b5cf6",
        "icon": "heart",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 3,
        "active": True,
    },
    {
        "slug": "students",
        "labels": {"en": "Students", "hi": "छात्र", "ta": "மாணவர்கள்"},
        "colour": "#10b981",
        "icon": "academic-cap",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 4,
        "active": True,
    },
    {
        "slug": "premium",
        "labels": {"en": "Premium", "hi": "प्रीमियम", "ta": "பிரீமியம்"},
        "colour": "#f59e0b",
        "icon": "sparkles",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 5,
        "active": True,
    },
    {
        "slug": "honeymoon",
        "labels": {"en": "Honeymoon", "hi": "हनीमून", "ta": "தேனிலவு"},
        "colour": "#f43f5e",
        "icon": "heart",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 6,
        "active": True,
    },
    {
        "slug": "adventure",
        "labels": {"en": "Adventure", "hi": "रोमांच", "ta": "சாகசம்"},
        "colour": "#14b8a6",
        "icon": "fire",
        "show_in_filter": True,
        "show_as_badge": True,
        "sort_order": 7,
        "active": True,
    },
]

BADGE_LABELS_SEED = [
    {
        "key": "early_bird",
        "labels": {"en": "Early bird"},
        "colour": "#8b5cf6",
        "enabled": True,
    },
    {
        "key": "guaranteed",
        "labels": {"en": "Guaranteed departure", "hi": "निश्चित प्रस्थान", "ta": "உறுதிப்படுத்தப்பட்ட பயணம்"},
        "colour": "#10b981",
        "enabled": True,
    },
    {
        "key": "few_seats",
        "labels": {"en": "Few seats left", "hi": "कुछ सीटें बची हैं", "ta": "சில இடங்களே உள்ளன"},
        "colour": "#f59e0b",
        "enabled": True,
    },
    {
        "key": "sold_out",
        "labels": {"en": "Sold out", "hi": "सीटें समाप्त", "ta": "முழுமையாக நிரம்பியது"},
        "colour": "#64748b",
        "enabled": True,
    },
    {
        "key": "fast_filling",
        "labels": {"en": "Fast filling", "hi": "तेजी से भर रहा है", "ta": "விரைவாக நிரம்புகிறது"},
        "colour": "#ef4444",
        "enabled": True,
    },
]

DEPARTURE_CITIES_SEED = [
    {
        "name": "Coimbatore",
        "state": "Tamil Nadu",
        "code": "CJB",
        "active": True,
        "sort_order": 0,
    },
]
