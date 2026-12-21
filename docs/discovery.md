# Dellivery NDR Rescue pilot

## Who needs what

A failed COD delivery creates a non-delivery report (NDR). Today 40 desk agents in
Gurugram call from a spreadsheet and reach about 35% of customers, sometimes
after the parcel is already on its way back. Each return costs ₹150–200 in
freight. The desk needs to see who still needs help, the courier needs one
correct instruction before the next run, and the customer needs a short way to
fix the failure in their language. Ops and finance need to know whether
intervention saves deliveries at a sustainable cost.

## Pilot flow and limits

Poll the open feed every minute after each full pass. Deduplicate by tenant and
NDR. Open a reason-specific chat in English, Hinglish, Hindi or Tamil. Ask for a
serviceable address with house number, landmark and PIN, an eligible delivery
date and slot, or consent to prepaid. Confirm the exact change before writing.
A refusal gets a chance to clarify and an explicit return confirmation. The TMS
owns payment collection. The desk can pause automation and send approved
localized replies. After 30 minutes of silence send one reminder, then assign
to the desk after another 30 minutes. STOP suppresses further contact immediately.

This pilot uses private browser chat links. A channel partner must distribute
links and provide delivery receipts before a real outreach trial. An open chat
can play the single reminder as a browser call. Exclude telephone dialing,
refunds, incentives, automatic returns for silence, and collecting payment details.

## How we will decide after four weeks

Use the same pilot brands, lanes and COD eligibility for the baseline and
intervention cohorts. Assign shipments once, retain a comparable desk-only
holdout, and report open shipments separately until both cohorts mature.

| Measure | Definition and decision |
| --- | --- |
| Timely outreach | First delivered chat within 30 minutes of failed attempt / eligible NDRs. Target 100%, with opt-outs reported separately. |
| RTO | Unique returned shipments / eligible shipments, using the same denominator as the 31% baseline. Target below 24%. Confirm the baseline denominator with ops before rollout. |
| Re-attempt success | Delivered on the next attempted run / shipments with a completed re-attempt. Target above 70%. |
| Resolution time | Median from failed attempt to confirmed resolution, under two hours. Also review the oldest unresolved cases. |
| Cost | Channel, compute and desk costs / incremental delivered shipments against holdout. Investigate above ₹10 per rescue. |

The console measures opened chats, confirmed workflow outcomes and time since
chat creation. Join shipment status, courier scans, channel receipts and costs
by AWB for business reporting. A booking or prepaid request is only a proxy for
a rescue. The sandbox cannot establish incremental deliveries.

## Week one and failure handling

Review contact latency, response rate, corrected PIN failures, opt-outs, handoffs,
duplicate writes and failed confirmations daily by brand, reason and language.
Sample false returns and misunderstood dates with the desk. If a wrong reschedule
is reported, pause the conversation, compare the customer confirmation with the
timeline and TMS, contact dispatch to correct the run, and get renewed consent.
Record the missed phrasing as a regression test before re-enabling that path.

The API allows 30 calls per minute per key. Track feed lag during bursts and
reserve capacity for writes before scaling. Reuse the same idempotency key after
a lost response. Unverified writes require desk review. Restrict transcript
access, enforce retention and encryption on deployment, and never forward raw
chat to a model provider or application logs.
