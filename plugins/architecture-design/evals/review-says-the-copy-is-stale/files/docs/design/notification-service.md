# Notification service: one queue per channel

- **Status:** Proposed
- **Revision:** 2, exported from the team wiki on 2026-01-15. The wiki holds the working copy.
- **Scope:** Module of the customer platform
- **Owner:** Platform team

## Summary

The notification service sends email, SMS and push messages for other services. This design gives each channel its own queue and worker pool, so that a slow SMS provider cannot delay email. The review must agree the queue layout and the retry policy.

## Problem, outcomes and goals

### Problem

Today one worker pool sends every message. When the SMS provider slows down, password-reset emails wait behind SMS messages for up to 20 minutes.

### Outcomes

| Outcome | Measure | Baseline today | Target |
| --- | --- | --- | --- |
| Password-reset email arrives quickly | 95th percentile send delay | 20 minutes during an SMS slowdown | under 1 minute |

### Quality goals, ranked

1. **Isolation between channels**: a slow channel does not delay another.
2. **No lost message**: every accepted message is sent or reported as failed.
3. **Low running cost**.

## Fundamental options

1. Do nothing: delays stay at 20 minutes during a slowdown. Rejected on goal 1.
2. One queue with priorities: cheaper, but a flood of high-priority SMS still blocks email. Rejected on goal 1.
3. One queue per channel (chosen).

## Building block view

| Part | Responsibility |
| --- | --- |
| Intake API | Accepts a message, writes it to the channel's queue |
| Channel queue | Holds messages for one channel |
| Channel worker | Sends messages, retries on failure |
| Provider adapter | Calls the email, SMS or push provider |

## Runtime view

### Failure modes

- **Provider down:** the worker retries three times with backoff, then marks the message failed.
- **Worker crash:** the message returns to the queue after its visibility timeout.

## Open questions

- Should failed messages go to a dead-letter queue?
