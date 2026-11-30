# Identity administration API

## Scope

This increment provides server-side account and role administration over the existing Django user, identity profile, role, and permission-code models. It does not create an employee/workforce record; that relationship belongs to the workforce module and will be connected when that bounded context is implemented.

## Routes

All routes are under `/api/v1/admin/identity/` and require an authenticated account.

| Method | Route | Required permission | Purpose |
|---|---|---|---|
| GET, POST | `users/` | `users.manage` | Paginated account list and account creation |
| GET, PATCH | `users/{id}/` | `users.manage` | Read or update name fields |
| PUT | `users/{id}/roles/` | `roles.manage` | Replace assigned active roles |
| POST | `users/{id}/password/` | `users.manage` | Set a new password after Django password validation |
| POST | `users/{id}/lock/` | `users.manage` | Lock an account |
| POST | `users/{id}/unlock/` | `users.manage` | Unlock an account |
| POST | `users/{id}/deactivate/` | `users.manage` | Deactivate an account |
| POST | `users/{id}/activate/` | `users.manage` | Activate and unlock an account |
| GET, POST | `roles/` | `roles.manage` | Paginated role list and role creation |
| GET, PATCH | `roles/{id}/` | `roles.manage` | Read or update a role and its permission set |
| GET | `permissions/` | `roles.manage` | Read active permission catalog |

## Security decisions

- Account creation uses Django's `create_user` and password hashing; plaintext passwords are never persisted or returned.
- Password reset runs the configured Django password validators.
- User creation never accepts staff/superuser flags or caller-selected account status.
- Role assignment is not bundled into user creation/update. This avoids granting a user-management-only operator privilege escalation through a role assignment.
- Role assignment is performed by role-management workflows; user status changes are explicit actions.
- Role managers may only grant permission codes they already hold, preventing self-escalation by editing or assigning roles. Superusers retain the bootstrap ability to delegate the active catalog.
- A user cannot lock or deactivate their own account through this API. Superuser accounts are protected from status changes through these routes.
- All administrative routes enforce `users.manage` or `roles.manage` on the server. Hiding client controls is not an authorization boundary.
- Lists are paginated (20 default, 50 maximum).
- Usernames and role codes are unique; role permission references must exist.
- No physical deletion route is exposed for users or roles.

## Deferred

- Linking accounts to employee records is deferred until the workforce bounded context exists.
- Durable audit-event persistence for account/role/permission changes must be connected to the audit module; these endpoints do not claim to provide that module yet.
- First-login password rotation and recovery/reset tokens need explicit product/security policy. Password changes use Django's password hash and session-auth-hash mechanism, invalidating existing sessions on their next authenticated request.
