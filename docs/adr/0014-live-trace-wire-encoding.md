# ADR 0014: Live trace wire encoding

[Decision index](README.md) · [Debug environment](../debugging.md) · [Protocol](../protocol.md) · [Schema](../../spec/trace.proto)

**Status:** Proposed on 2026-12-01 by the requirements engineer's request; team review pending. No emitter, collector or decoder implements it yet. Refines the compact-record export described in [debugging](../debugging.md#buffering-and-observation-overhead); it changes neither `spec/motion.proto`, `spec/reference-profile.json` nor the normalized trace-v1 JSONL contract.

## Context

The debug environment requires every producer to export compact trace records asynchronously to the Windows collector on reference UDP port 41030, within the central 1,200-byte datagram limit. The normalized offline representation is trace-v1 JSONL, defined in the debug-units [trace format](https://github.com/motion-tennis/debug-units/blob/main/docs/trace-format.md), and checked by its offline auditor. The live wire encoding was open: JSONL is explicitly not the high-rate wire format, and the earlier proposal used 64-byte records with session-scoped dictionary indices and a separately exported dictionary/session descriptor, where a missing descriptor makes records undecodable.

Controller firmware needs this encoding for complete transaction accounting ([F-06](../requirements.md#functional-requirements), [N-04](../requirements.md#nonfunctional-requirements)); Pi and Windows producers need the same encoding for stage and batch correlation.

## Proposal

- **One schema for all producers.** [`spec/trace.proto`](../../spec/trace.proto), package `motion.trace.v1`, trace wire version 1.0, with nanopb bounds in [`spec/trace.options`](../../spec/trace.options). It is a separate top-level message, not a body of `motion.v03.Envelope`: trace batches are diagnostic, travel on their own port and must not change gameplay schema hashes.
- **One `TraceBatch` per UDP datagram**, at most 1,200 bytes, Protobuf with the canonical encoding rules of the [protocol](../protocol.md#envelope-versioning-and-scalar-validation). No application retransmission; loss is made visible, never repaired by blocking a producer.
- **Self-describing batches instead of a separate descriptor.** Each batch header carries the producer `source_id`, 16-byte `source_session_id`, `clock_id`, 16-byte `run_id` (empty while unassigned), `batch_seq`, `first_event_seq`, `base_mono_us`, the cumulative `dropped_events_total` and `oldest_retained_event_seq`. Other 16-byte sessions referenced in the batch (another controller's session, a game session) are listed once in `session_ids` and referenced by 1-based index. A lost batch therefore loses only its own events, never the meaning of other batches.
- **Compact events.** `event_seq` is implicit (`first_event_seq` plus position, contiguous within a batch). `mono_us` is a signed delta to `base_mono_us`, because ring order need not be time order (for example a timeout recorded after a later start). Event types, reasons and outputs are enums that map one-to-one to trace-v1 names. A transaction is `{controller_id, session_ref, request_seq}`; `session_ref = 0` is the batch's own source session. Correlation identities (message type and sequence, batch, query, event index, writer epoch, state version, tick, frame, person, game session, association, calibration, clock mapping, queue depth, batch members) and the agreed IMU marker fields are optional fields that cost nothing when absent.
- **Batch size by bytes, not record count.** A producer adds events while the encoded batch stays within 1,200 bytes and exports when the batch is full or the export delay expires. The existing reference export delay of 10 ms is retained. The fixed "eight records per batch" is replaced by this byte bound. A single event with every field at its maximum and a full session dictionary encodes to 616 bytes, so every event fits.
- **Required controller events.** Every started measurement emits `transaction_start`, `packet_send` when the input is handed to the network stack, and exactly one terminal `application_response`, `transaction_timeout` or `input_dropped`. Cue, discard, fault and link events follow the [required trace points](../debugging.md#required-component-instrumentation).
- **Loss reporting by the producer.** When ring records were lost, the producer emits a `LOG_DROP` event with the loss delta in its own event sequence, as trace-v1 requires. The cumulative `dropped_events_total` in every header is a cross-check that survives lost batches.
- **Collector normalization.** The collector converts every event losslessly into one trace-v1 JSONL record, supplies the run header and keeps batch/event sequence gaps and reported loss as separate evidence. The mapping is specified in the debug-units [trace format](https://github.com/motion-tennis/debug-units/blob/main/docs/trace-format.md#live-wire-encoding).
- **Versioning.** Collectors reject another major version. Minor versions may add optional fields and enum values only; a collector decodes known fields of a newer minor version, preserves unknown enum values numerically and counts the batch as partially understood.

## Size and rate

Measured with the Python Protobuf encoder for the schema in this change (values at the 2^56 - 1 limit where they vary):

| Case | Encoded size |
| --- | --- |
| Batch header, no session dictionary | ≤ 87 bytes |
| Typical controller event (`transaction_start`, `packet_send` or `application_response`) | about 20 bytes |
| Typical controller events per 1,200-byte batch | 55 |
| Largest possible event | 382 bytes |

At 200 Hz a controller emits about three events per measurement, roughly 600 events/s or 12 KB/s. With the 10 ms export delay this is about 100 datagrams/s of about 200 bytes per controller, in addition to 200 `controller_input` and 200 `feedback_result` datagrams/s. A 50 ms delay would reduce it to about 20 datagrams/s of about 600 bytes. The delay is a run parameter to benchmark, as are the ring capacities.

## Consequences and alternatives

Producers need a nanopb or Protobuf encoder for one more schema. Embedded producers should encode events incrementally into the datagram buffer; the full static `TraceBatch` structure (nanopb bound about 30 KB) is intended for host decoders. The 64-byte on-device ring record and the ring capacities in [debugging](../debugging.md#buffering-and-observation-overhead) remain internal formats and are unchanged.

Alternatives considered: JSON per event (about four times larger and explicitly ruled out for high-rate events); fixed binary C structures (no versioning, endianness and alignment risks, a second codec); embedding traces in `motion.v03.Envelope` (couples diagnostics to the gameplay schema hash); a separate dictionary descriptor (a lost descriptor makes otherwise received records undecodable).

## Validation needed

Generate host codecs from the schema and add encode/decode, canonical-encoding, size-bound and malformed-batch fixtures. Implement the collector normalization and run the existing trace auditor on its output. On devices, measure encode cost, ring loss, datagram rate and the effect of trace export on controller timing with export enabled and disabled, for both the 10 ms and a longer export delay. Record ring capacities and the export delay in the run manifest; add them to the reference profile only through a reviewed profile change.
