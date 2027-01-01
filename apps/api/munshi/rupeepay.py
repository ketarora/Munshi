"""Synthetic prices for simulated capabilities. All values are paise."""

GAS_CYLINDER_PAISE = 110000

# Demo catalog used only by FakeBiller when a family links an account in demo mode.
# A live biller adapter replaces these amounts with the biller's own response.
BILLER_CATALOG = {
    "bijli": {"label": "Bijli", "demo_paise": 124000},
    "paani": {"label": "Paani", "demo_paise": 75000},
    "mobile": {"label": "Mobile", "demo_paise": 29900},
}

# BBPS-style board metadata catalog: different boards require different customer parameters
# (e.g. Consumer Number + BU Code for MSEDCL vs Account ID for BESCOM vs K Number for JVVNL).
BBPS_BILLER_CATALOG = {
    "MSEDCL": {
        "code": "MSEDCL",
        "category": "bijli",
        "name": "MSEDCL (Mahavitaran)",
        "region": "Maharashtra",
        "demo_paise": 124000,
        "params": [
            {"key": "consumer_no", "label": "Consumer Number (12 digits)", "pattern": r"^\d{12}$", "placeholder": "170001234567"},
            {"key": "bu_code", "label": "Billing Unit / BU Code (4 digits)", "pattern": r"^\d{4}$", "placeholder": "4110"},
        ],
    },
    "BESCOM": {
        "code": "BESCOM",
        "category": "bijli",
        "name": "BESCOM (Bengaluru)",
        "region": "Karnataka",
        "demo_paise": 142000,
        "params": [
            {"key": "account_id", "label": "Account ID (10 digits)", "pattern": r"^\d{10}$", "placeholder": "9012345678"},
        ],
    },
    "JVVNL": {
        "code": "JVVNL",
        "category": "bijli",
        "name": "JVVNL (Jaipur Vidyut)",
        "region": "Rajasthan",
        "demo_paise": 118000,
        "params": [
            {"key": "k_number", "label": "K Number (12 digits)", "pattern": r"^\d{12}$", "placeholder": "210456789012"},
        ],
    },
    "BRPL": {
        "code": "BRPL",
        "category": "bijli",
        "name": "BSES Rajdhani (Delhi)",
        "region": "Delhi NCR",
        "demo_paise": 124000,
        "params": [
            {"key": "ca_number", "label": "CA Number (9 digits)", "pattern": r"^\d{9}$", "placeholder": "102345678"},
        ],
    },
    "DJB": {
        "code": "DJB",
        "category": "paani",
        "name": "Delhi Jal Board",
        "region": "Delhi NCR",
        "demo_paise": 75000,
        "params": [
            {"key": "k_no", "label": "K Number (10 digits)", "pattern": r"^\d{10}$", "placeholder": "4412345678"},
        ],
    },
    "AIRTEL_POSTPAID": {
        "code": "AIRTEL_POSTPAID",
        "category": "mobile",
        "name": "Airtel Postpaid / Prepaid",
        "region": "Pan-India",
        "demo_paise": 29900,
        "params": [
            {"key": "mobile_no", "label": "Mobile Number (10 digits)", "pattern": r"^[6-9]\d{9}$", "placeholder": "9812345678"},
        ],
    },
}
MEDICINE_PRICES_PAISE = {
    "dawai": 64000,
    "bp": 45000,
    "sugar": 38000,
    "tablet": 52000,
}
