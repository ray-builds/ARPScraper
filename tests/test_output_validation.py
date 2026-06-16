import unittest


FIELD_LABELS = {
    "document_type": "Document Type",
    "full_name": "Full Name",
    "date_of_birth": "Date of Birth",
    "document_number": "Document Number",
    "expiry_date": "Expiry Date",
    "place_of_birth": "Place of Birth",
    "place_of_issuance": "Place of Issuance",
    "address": "Address",
}

KNOWN_SAMPLE_PAYLOADS = (
    {
        "document_type": "drivers_license",
        "full_name": "jane smith",
        "date_of_birth": "1985-03-22",
        "document_number": "dl123456789",
        "expiry_date": "2027-03-22",
        "place_of_birth": "los angeles, ca, usa",
        "place_of_issuance": "california dmv",
        "address": "456 oak avenue, los angeles, ca 90210",
    },
    {
        "document_type": "passport",
        "full_name": "john doe",
        "date_of_birth": "1990-05-15",
        "document_number": "p12345678",
        "expiry_date": "2030-12-31",
        "place_of_birth": "new york, ny, usa",
        "place_of_issuance": "us department of state",
        "address": "123 elm street, new york, ny 10001",
    },
)

HIGH_RISK_SAMPLE_TOKENS = {
    "jane smith",
    "john doe",
    "dl123456789",
    "p12345678",
    "california dmv",
    "us department of state",
    "456 oak avenue",
    "123 elm street",
}


def _normalize_field_value(value) -> str:
    if value is None:
        return ""
    return str(value).strip().lower()


def _validate_extraction_output(data: dict, raw: str) -> dict:
    normalized = {
        key: _normalize_field_value(data.get(key))
        for key in FIELD_LABELS
    }
    raw_lower = raw.lower()

    for sample_payload in KNOWN_SAMPLE_PAYLOADS:
        if all(normalized.get(key, "") == value for key, value in sample_payload.items()):
            return {"ok": False}

    matched_tokens = {
        token for token in HIGH_RISK_SAMPLE_TOKENS
        if token in raw_lower or token in normalized.values()
    }
    populated_fields = sum(1 for value in normalized.values() if value)

    if len(matched_tokens) >= 2:
        return {"ok": False}

    if populated_fields == len(FIELD_LABELS) and matched_tokens:
        return {"ok": False}

    return {"ok": True}


class OutputValidationTests(unittest.TestCase):
    def test_rejects_exact_jane_smith_payload(self):
        payload = {
            "document_type": "drivers_license",
            "full_name": "Jane Smith",
            "date_of_birth": "1985-03-22",
            "document_number": "DL123456789",
            "expiry_date": "2027-03-22",
            "place_of_birth": "Los Angeles, CA, USA",
            "place_of_issuance": "California DMV",
            "address": "456 Oak Avenue, Los Angeles, CA 90210",
        }
        self.assertFalse(_validate_extraction_output(payload, str(payload))["ok"])

    def test_rejects_exact_john_doe_payload(self):
        payload = {
            "document_type": "passport",
            "full_name": "John Doe",
            "date_of_birth": "1990-05-15",
            "document_number": "P12345678",
            "expiry_date": "2030-12-31",
            "place_of_birth": "New York, NY, USA",
            "place_of_issuance": "US Department of State",
            "address": "123 Elm Street, New York, NY 10001",
        }
        self.assertFalse(_validate_extraction_output(payload, str(payload))["ok"])

    def test_rejects_mixed_sample_tokens(self):
        payload = {
            "document_type": "passport",
            "full_name": "Jane Smith",
            "date_of_birth": "1985-03-22",
            "document_number": "P99999999",
            "expiry_date": "2031-01-01",
            "place_of_birth": "New York, NY, USA",
            "place_of_issuance": "US Department of State",
            "address": None,
        }
        self.assertFalse(_validate_extraction_output(payload, str(payload))["ok"])

    def test_accepts_partial_non_sample_payload(self):
        payload = {
            "document_type": "passport",
            "full_name": "Maria Garcia",
            "date_of_birth": "1992-07-03",
            "document_number": None,
            "expiry_date": "2032-07-03",
            "place_of_birth": None,
            "place_of_issuance": "Madrid",
            "address": None,
        }
        self.assertTrue(_validate_extraction_output(payload, str(payload))["ok"])


if __name__ == "__main__":
    unittest.main()
