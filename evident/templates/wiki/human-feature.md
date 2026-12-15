<!-- wiki-feature: FEAT-<number> -->
# <feature name>

## What it does
<purpose from the user's point of view, who can use it>

## How it works
```mermaid
sequenceDiagram
  User->>Screen: <action>
  Screen->>API: <request>
```
<the internal steps in plain words. Give the code location the first time it comes up>

## Exceptions and limits
- <what the user sees on bad input, missing permission or an external failure, and how to recover>

## Why it was built this way
<alternatives considered and the reason for the choice. If there is no record, write "no record". Do not present an after-the-fact guess as a decision>

## When changing it
<affected files, tests to run>

## Verification status
<mock-verified / verified for real / not verified, and the merge record that last confirmed it>
