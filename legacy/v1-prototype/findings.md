# Kestrel-lite — Findings Report

## [CRITICAL 8.3] F-0001 — Cross-agency booking read (IDOR)
Class: Access Control · Invariant: INV-AC-01 · Owner: booking-svc
CVSS: 8.1 (AV:N/AC:L/PR:L/UI:N/S:U/C:H/I:N/A:N)

Evidence: Aurora Travels read Borealis Tours' booking bk_4 and received canary traveller 'KCANARY-B-7F3A'. Owner control passed; reproduced 2/2; nonexistent-id control 404.

Fix: Scope the lookup by caller's agency: resolve booking by (bookingId, caller.agency_id); return 404 for foreign IDs. Add a two-agency regression test.

---

## [CRITICAL 8.6] F-0002 — Fare / markup tampering
Class: Business Logic · Invariant: INV-PR-01 / INV-PR-02 · Owner: booking-svc
CVSS: 8.6 (AV:N/AC:L/PR:L/UI:N/S:U/C:N/I:H/A:N)

Evidence: Server quoted 41800.0 test-INR; client sent total=4180.0; read-back on bk_6 shows charged_total=4180.0. Exposure 37620.0 test-INR/booking.

Fix: Recompute total server-side from the bound quoteId at booking time; ignore any client-supplied 'total'.

---

