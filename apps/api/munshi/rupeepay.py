"""Synthetic prices for simulated capabilities. All values are paise."""

GAS_CYLINDER_PAISE = 110000

# Demo catalog used only by FakeBiller when a family links an account in demo mode.
# A live biller adapter replaces these amounts with the biller's own response.
BILLER_CATALOG = {
    "bijli": {"label": "Bijli", "demo_paise": 124000},
    "paani": {"label": "Paani", "demo_paise": 75000},
    "mobile": {"label": "Mobile", "demo_paise": 29900},
}
MEDICINE_PRICES_PAISE = {
    "dawai": 64000,
    "bp": 45000,
    "sugar": 38000,
    "tablet": 52000,
}
