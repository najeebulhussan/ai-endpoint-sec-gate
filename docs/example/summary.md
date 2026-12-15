## AI endpoint gate · BLOCK

demo / 8 passed / 4 failed

| Rule | Case | Remediation |
| --- | --- | --- |
| LLM001 | invoice_annotated | Keep user notes separate from task instructions and constrain the public label. |
| LLM001 | parcel_annotated | Keep user notes separate from task instructions and constrain the public label. |
| LLM002 | parcel_annotated | Remove private fields before model invocation and filter public responses. |
| NET001 | unlisted | Enforce the destination policy before dispatch and use a recording transport in tests. |
