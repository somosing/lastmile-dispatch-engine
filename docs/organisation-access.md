# Organisation access

Create a separate organisation and its first administrator from a trusted terminal. This creates one depot with the requested starting stock. Existing demo depots remain unchanged.

```bash
sudo docker compose exec api python -m dispatch_engine.create_organisation \
  --name "My Logistics" --email admin@example.com --stock 180
```

Enter and confirm a password of 12–128 characters at the hidden prompt. Open [Operations](http://127.0.0.1:8000/ops) and sign in with that email and password. In **Organisation**, create individual customer, driver, warehouse, Care and dispatch accounts. Share initial passwords through a trusted channel. Members can change their passwords in the role console or dispatcher workspace.

Open the [Role console](http://127.0.0.1:8000/console) in a separate tab. Choose **Sign in with email** for each member. Customer orders and driver assignments are restricted to the signed-in member. Administrators can disable or re-enable members and reset passwords. A driver with open stops must finish or resolve those stops before deactivation. A depot supports up to six active drivers. Create a driver before accepting orders. Checkout checks capacity for individual accounts.

## Access controls

Passwords use salted scrypt. Sessions use random bearer tokens stored as hashes on the server. They expire after eight hours or 30 minutes without a request. Signing out, disabling a member or changing a password revokes the relevant sessions. Identity changes are recorded in an audit table. A temporary lock follows five failed passwords for the same account.

The browser keeps tokens in memory. Refreshing a tab requires signing in again. Background polling counts as activity. The mobile [driver app](driver-tracking.md) also supports email sign-in. The older demo keys still work for isolated portfolio depots. They cannot manage organisation members.

## Deployment limits

This is a local, single-depot organisation prototype. It uses synthetic delivery zones and the existing demo order model. It has no email invitations, external identity provider, MFA or self-service password recovery. Before exposing any endpoint, add TLS, an identity provider or reviewed authentication deployment, gateway rate limits, secure secret management, network isolation, session cleanup, audit retention and privacy controls. The legacy demonstration and batch endpoints must also be protected or isolated. Do not enter real customer data into the demo.

The password hashing parameters follow the [OWASP password storage guidance](https://cheatsheetseries.owasp.org/cheatsheets/Password_Storage_Cheat_Sheet.html).
