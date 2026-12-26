# PR or MR description

## Reader

An engineer reviewing or using the change.

## Structure

**Fix,** departing from [One message first](principles.md#one-message-first):

1. **Before:** what went wrong?
2. **After:** what happens now?
3. **Root cause:** why? If unknown, say so.

**Feature:** what does it do, how is it used, what needs review?

**Other change:** what changed, and why?

## Form

Fix: one or two sentences per part. Feature: numbered steps with commands. Leave out what the diff shows.

## Check

Skip [Read it as the reader](principles.md#read-it-as-the-reader).

- Is the change clear?
- Feature: is each command checked against the change?
