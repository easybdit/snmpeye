# Design: admin and viewer roles

Status: **implemented** (decisions taken: viewers see host names and IP addresses; viewers do not see discovery; audit log later; maximum 50 accounts; no self-registration; 12-hour sessions for both roles).

## Goal

Let people who need to see the network (for example a NOC shift, a support agent or a manager) look at devices, graphs, alerts and reports, without being able to change anything or see secrets.

## Roles

| Role | Can do |
|---|---|
| **admin** | Everything: devices, agents, templates, discovery, users, settings |
| **viewer** | Read-only: overview, devices (name and state), host list, graphs, alerts, inventory, CSV report |

A viewer never sees: SNMP communities, agent or admin tokens, the recovery code, password hashes, discovery scan details, or the audit log.

## What changes in the system

1. **Users table** in the database: `username`, `password_hash` (PBKDF2, same as now), `role` (`admin` or `viewer`), `created_at`, `disabled` flag.
2. **Existing admin** stays as today. The setup wizard creates user `admin` with role `admin`. A migration adds the table and copies the current password hash, so existing installations keep working.
3. **Sign-in** takes a username and password. The session records the user and the role.
4. **One permission check:** each API route declares the role it needs. `read` for views, `admin` for every write and for discovery. The current `_admin_error` becomes `require(role)`.
5. **UI:** the role comes from `/api/v1/setup`. Write buttons and forms are hidden for viewers. The server still enforces it; hiding is only convenience.
6. **Audit log:** every admin write is recorded (who, when, what, from which address). Viewers cannot read it.

## Permission map (proposal)

| Endpoint group | viewer | admin |
|---|---|---|
| `/healthz`, `/metrics` | yes (site login) | yes |
| `GET` targets, agents, alerts, inventory, history, availability, `reports/devices.csv` | yes | yes |
| `GET /api/v1/devices` | names and state only, no community **[decide]** on host IP | full (still no community) |
| `POST`, `PUT`, `DELETE` devices, and `/test` | no | yes |
| Agents and templates (write) | no | yes |
| `/api/v1/discovery` | no | yes |
| `/api/v1/users` | no | yes |

## Users management

- An admin creates a viewer with a username and a one-time password. The viewer changes it on first sign-in.
- An admin can disable or delete a user. A disabled user's sessions end at once.
- The last active admin cannot be disabled or demoted, so nobody locks everyone out.
- Viewers cannot create or change users, and cannot change their own role.

## Security rules

- The role is decided on the server from the session, never from a request field.
- Rate limit and lockout apply per username and per address (today it is per address only).
- Password rules stay the same (12 characters minimum).
- The admin token for scripts stays admin-only.

## Decisions needed

1. **[decide]** Can a viewer see device IP addresses (`host`)? Yes is simpler. No hides the network layout from viewers.
2. **[decide]** Should a viewer see discovery results? Proposal: no.
3. **[decide]** Build the audit log now, or after the roles work?
4. **[decide]** Maximum number of users (proposal: 50). Is self-registration ever allowed? Proposal: never.
5. **[decide]** Session length for viewers. Proposal: the same 12 hours as admins.

## Work plan after the decisions

1. Migration: users table, copy the existing admin hash.
2. Sign-in with username; the session carries the role.
3. Route-by-route permission map, with a test per route (a viewer gets 403 on every write).
4. UI: hide write controls for viewers; a Users page for admins.
5. Audit log (if chosen).
6. Documentation and a browser test with both roles.
