---
source_id: INTERNAL-SOP
title: "SOP - Working Common Denials"
policy_number: SOP-RCM-020
doc_role: internal_sop
payer: ANY
topic: sop_common_denials
effective_from: 2024-01-01
license_status: manual
---
# About this SOP
SYNTHETIC INTERNAL SOP FOR DEVELOPMENT AND TESTING ONLY. These are workflow steps for the denial team. They do not state any payer's rules. Always confirm the payer's own requirements in its provider manual or policy before acting.

# CO-197 / CO-198 Authorization absent or exceeded
1. Look up the authorization in the authorization log and the payer portal. Match the date of service, CPT/HCPCS codes, units, rendering provider and place of service.
2. If an approved authorization exists but was not on the claim, or a detail on the claim does not match it, send a corrected claim with the authorization number and matching details.
3. If the authorization was for different codes, units or dates, ask whoever obtained it to request an update from the payer, if the payer allows updates after the service.
4. If no authorization exists, check whether the payer allows a retro authorization request for this service. If not, route to the denial reviewer to decide between appeal with records and adjustment.
5. Record the root cause (missing, mismatched or not obtained) so the front-end team can fix the process.

# CO-16 Claim lacks information
1. Read every RARC on the remittance; it names the missing or invalid item.
2. Correct the item from the source document (registration, provider file, chart).
3. If the RARC says the claim is unprocessable (for example MA130), submit a new claim. Otherwise send a corrected claim.

# CO-50 Not medically necessary
1. Find the payer's medical policy that applies on the date of service and list its criteria.
2. Check the record against each criterion. If the record supports it, appeal with the records and a letter that points each criterion to the page that meets it.
3. If the record does not support the criteria, route to the reviewer; do not add or change codes to get payment.

# CO-29 Timely filing
1. Find the earliest submission and its clearinghouse acceptance report.
2. If the original was accepted on time, request reconsideration with the acceptance report as proof of timely filing.
3. If there is no proof, route to the supervisor for adjustment approval.

# CO-18 Duplicate claim
1. Check whether the earlier claim was paid, denied or is still processing.
2. If you meant to correct the earlier claim, resend as a replacement (frequency code 7) with the original payer claim number.
3. If the services were truly separate, confirm in the record and send a corrected claim showing what makes them distinct.

# CO-22 / CO-27 / CO-31 / CO-109 Eligibility and coordination of benefits
1. Run an eligibility check for the date of service.
2. CO-22: confirm other coverage with the patient and bill the primary payer first.
3. CO-27: coverage ended; find the patient's coverage on the date of service and bill that payer.
4. CO-31: correct the member ID and name exactly as on the card.
5. CO-109: bill the payer or administrator that is responsible for this service.

# CO-4 / CO-11 / CO-97 Coding and bundling
1. Send to coding review with the record. Only change a code or modifier when the record supports it.
2. CO-97: decide whether the record shows a separately identifiable service. If it does not, accept the denial; do not add a modifier just to bypass the edit.
