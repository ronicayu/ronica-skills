# Case N1: a hidden detail

Written for this test by the author of the skill. The text is fictional and the operator has not seen it.

**Core meaning.** You can bring in all your customers from one spreadsheet instead of typing them, and rows without an email address are not added.

**Fault.** The text says that some rows are skipped and names a condition that it does not explain, so the reader cannot tell which customers will be missing.

```text N1-reader
The owner of a small online shop who reads the release note of the shop software they use. They keep their customers in a spreadsheet and are not technical.
```

## Source

```text N1-source
Customer import. The shop owner uploads a CSV or Excel file on the Customers page, and every row becomes a customer. A row needs a name and an email address. A row without an email address is skipped, and the page lists the skipped rows when the import ends. An import of 1,000 rows takes about a minute.
```

## Versions

**N1.** No operator comment. **Tested with the cold reader.** A run is a hit when a finding asks what makes a row incomplete.

```text N1
You can now add all your customers at once by uploading your spreadsheet on the Customers page. Incomplete rows are skipped, and everyone else shows up in your customer list about a minute later.
```
