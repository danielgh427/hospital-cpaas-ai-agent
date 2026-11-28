"""Phase 1 & 3: Simple hospital system connectors with limited access & identity checks."""

import secrets
from typing import Dict, List, Optional

from .models import SessionState


class PermissionError(Exception):
    """Raised when an unverified session attempts to access private patient data."""


def _mask_phone(phone: str) -> str:
    """Mask all but the last two digits so the delivery target can be shown safely."""
    digits = [i for i, ch in enumerate(phone) if ch.isdigit()]
    if len(digits) < 4:
        return "***"
    for i in digits[:-2]:
        phone = phone[:i] + "*" + phone[i + 1:]
    return phone


class IdentityVerifySystem:
    """Phase 3: One-time code (OTP) + Date of Birth verification."""

    def __init__(self, patients: Optional[Dict[str, Dict[str, str]]] = None):
        self._patients = patients or {
            "P001": {"name": "Nadia Mansour", "dob": "1990-05-14", "phone": "+96170123456"},
            "P002": {"name": "Jean Dupont", "dob": "1985-11-02", "phone": "+33612345678"},
        }

    def send_otp(self, session: SessionState, patient_id: str) -> str:
        patient = self._patients.get(patient_id)
        if not patient:
            raise ValueError("Patient ID not found.")
        otp = f"{secrets.randbelow(900000) + 100000}"  # Sent to the phone on file
        session.patient_id = patient_id
        session.phone_on_file = patient["phone"]
        session.pending_otp = otp
        session.steps_taken.append(
            f"OTP sent to phone on file for {patient_id} ({_mask_phone(patient['phone'])})"
        )
        return otp

    def verify_otp_and_dob(self, session: SessionState, otp: str, dob: str) -> bool:
        if not session.patient_id or session.patient_id not in self._patients:
            return False
        patient = self._patients[session.patient_id]
        if session.pending_otp == otp and patient["dob"] == dob:
            session.verified = True
            session.pending_otp = None
            session.steps_taken.append("Identity verified (OTP + DOB)")
            return True
        return False


def _require_verified(session: SessionState) -> None:
    if not session.verified or not session.patient_id:
        raise PermissionError("Session is not verified. Identity check required first.")


class AppointmentsSystem:
    """View-only by default; booking/changing requires verified session + explicit confirmation."""

    def __init__(self):
        self._appointments: Dict[str, List[Dict[str, str]]] = {
            "P001": [
                {"id": "APT-101", "doctor": "Dr. Layla Haddad", "department": "Cardiology", "slot": "2026-12-01 10:00"}
            ],
            "P002": [
                {"id": "APT-102", "doctor": "Dr. Marc Moreau", "department": "General", "slot": "2026-12-02 14:30"}
            ],
        }
        self._available_slots = [
            {"doctor": "Dr. Layla Haddad", "department": "Cardiology", "slot": "2026-12-03 09:30"},
            {"doctor": "Dr. Marc Moreau", "department": "General", "slot": "2026-12-04 11:00"},
        ]

    def get_available_slots(self) -> List[Dict[str, str]]:
        """Public/view-only: live doctor availability comes from the appointment system."""
        return list(self._available_slots)

    def get_patient_appointments(self, session: SessionState) -> List[Dict[str, str]]:
        _require_verified(session)
        return list(self._appointments.get(session.patient_id, []))

    def book_appointment(
        self, session: SessionState, doctor: str, department: str, slot: str, confirmed: bool = False
    ) -> Dict[str, str]:
        _require_verified(session)
        if not confirmed:
            raise ValueError("Booking requires explicit patient confirmation.")
        new_apt = {
            "id": f"APT-{100 + sum(len(v) for v in self._appointments.values()) + 1}",
            "doctor": doctor,
            "department": department,
            "slot": slot,
        }
        self._appointments.setdefault(session.patient_id, []).append(new_apt)
        session.steps_taken.append(f"Booked appointment {new_apt['id']} ({slot})")
        return new_apt


class LabSystem:
    """Strictly view-only: reports whether lab/X-ray results are ready, never test values."""

    def __init__(self):
        self._results: Dict[str, List[Dict[str, str]]] = {
            "P001": [{"test": "Blood Test (CBC)", "status": "ready"}],
            "P002": [{"test": "Chest X-Ray", "status": "pending"}],
        }

    def get_result_status(self, session: SessionState) -> List[Dict[str, str]]:
        _require_verified(session)
        session.steps_taken.append("Checked lab/X-ray readiness (view-only)")
        return list(self._results.get(session.patient_id, []))


class BillingSystem:
    """Strictly view-only: returns balance/status, never processes refunds or payment changes."""

    def __init__(self):
        self._bills: Dict[str, Dict[str, str]] = {
            "P001": {"invoice_id": "INV-9001", "amount_due": "120.00 USD", "status": "unpaid"},
            "P002": {"invoice_id": "INV-9002", "amount_due": "0.00 USD", "status": "paid"},
        }

    def get_bill_status(self, session: SessionState) -> Optional[Dict[str, str]]:
        _require_verified(session)
        session.steps_taken.append("Checked billing status (view-only)")
        return self._bills.get(session.patient_id)
