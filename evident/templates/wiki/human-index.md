# <service name>: guide for developers

<!-- Entry point of the human wiki. The goal: a developer new to the code learns the structure, features, reasons and how to change things without reading all of it. -->

## At a glance
<what the service does, for whom, and how far, in 3 lines>

## Architecture
```mermaid
flowchart LR
  User --> Screen --> API --> Storage
```
<what each arrow in the diagram does, and why it is split this way>

## Features
| Feature | Description | Verification status |
|---|---|---|
| [<feature name>](features/<FEAT-001>.md) | <one line> | <mock-verified / verified for real / not verified, date> |

## Running it the first time
<commands and how to confirm>

## When changing things
<what is affected by changing where, and which checks to run>

## Current limits
<unverified items, known problems, debt>
