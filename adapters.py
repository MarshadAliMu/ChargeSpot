"""Simulated external services (Table 9). A real provider would replace only this file."""
import math
import secrets

# Driver positions the user can choose from (stands in for the phone's GPS).
LOCATIONS = {
    "imsiu": ("IMSIU Campus", 24.8153, 46.7010),
    "olaya": ("Olaya", 24.6949, 46.6853),
    "granada": ("Granada", 24.7806, 46.7289),
    "diriyah": ("Diriyah", 24.7340, 46.5750),
}


class MapsAdapter:
    @staticmethod
    def distance_km(lat1, lng1, lat2, lng2):
        """Straight-line distance between two GPS points (haversine formula)."""
        lat1, lng1, lat2, lng2 = map(math.radians, (lat1, lng1, lat2, lng2))
        a = (math.sin((lat2 - lat1) / 2) ** 2
             + math.cos(lat1) * math.cos(lat2) * math.sin((lng2 - lng1) / 2) ** 2)
        return 6371 * 2 * math.asin(math.sqrt(a))


class PaymentGatewayAdapter:
    @staticmethod
    def tokenize(card_number):
        """Return (token, last four digits). The full number is never stored."""
        last_four = card_number[-4:]
        return f"tok_{secrets.token_hex(8)}_{last_four}", last_four

    @staticmethod
    def charge(token, amount):
        """Return (success, transaction reference). Cards ending in 0000 are declined."""
        reference = "TXN-" + secrets.token_hex(6).upper()
        return not token.endswith("_0000"), reference


class NotificationAdapter:
    @staticmethod
    def send(email, channel, subject):
        print(f"[Simulated {channel}] To {email}: {subject}")
