"""IBAN helpers used by the onboarding form (batch files are already checked there)."""
import string

LENGTHS = {"AT": 20, "BE": 16, "DE": 22, "ES": 24, "FR": 27, "IT": 27, "NL": 18, "PT": 25}


def normalise(iban):
    """Upper case without spaces."""
    return "".join(iban.split()).upper()


def checksum_ok(iban):
    """The ISO 13616 mod-97 check."""
    text = normalise(iban)
    if len(text) < 5 or any(c not in string.ascii_uppercase + string.digits for c in text):
        return False
    moved = text[4:] + text[:4]
    return int("".join(str(int(c, 36)) for c in moved)) % 97 == 1


def valid(iban):
    text = normalise(iban)
    expected = LENGTHS.get(text[:2])
    if expected is not None and len(text) != expected:
        return False
    return checksum_ok(text)


def masked(iban):
    """For logs: country and last four characters only."""
    text = normalise(iban)
    return f"{text[:2]}...{text[-4:]}" if len(text) > 6 else "..."
