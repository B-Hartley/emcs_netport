# EMCS NetPort history messages

[Browse the 37 examples](messages.json) covering 25 distinct event titles observed in two NetPort history exports. This is a vocabulary sample, not a chronological event log or a complete list of possible portal messages.

Each JSON object contains the portal's `title` and `detail` as read by the integration. The title excludes the leading time. The examples are sorted by title and detail. Whitespace is normalized, the open/close reference is synthetic (`Ref:9000`), and temporary service windows use illustrative dates and times. The original timeline, forms and hidden fields are omitted.

## Reading the variants

- Preserve the distinction between `Alarm` and `Signal`. For example, the exports contain both `Alarm Fire Fault` and `Signal Fire Fault`.
- Open and close messages occur over both ADSL and GPRS. A transport label alone does not indicate a communication failure.
- The six `Signal Restore` examples differ by channel. Some include both alarm and restore text. `Signal Restore Overdue (I)` is a separate title.
- A single detail can contain both `Restore` and `Alarm`. Keep their order and the channel number when testing parsers.
- The service reports distinguish category-level web changes from customer-level engineer changes. The exports do not explicitly label a fire test or identify a generic fault as a power failure. For this installation, Category 6 is interpreted as a fire test window and Channel 6 as a system fault.

These examples describe observed messages. Inclusion does not imply that the integration recognizes a message or exposes a dedicated sensor for it.
