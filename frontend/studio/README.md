# Saadat Studio

Isolated Persian RTL design prototype. From frontend run npm ci and npm run dev, then open http://127.0.0.1:3000/studio/ . The normal application entry is unchanged.

The 14 groups use synthetic manager-view fixtures. Try opening a patient, switching calendar views and selecting teeth in FDI or Palmer. Shared table and dialog layouts are design studies. Actions do not persist clinical or financial records. Do not enter real patient information. Validation, role enforcement, reconciliation and server integration require a separate implementation and review.

## Design inputs

- [Reference desktop project](https://github.com/DarkNightmare325/dr/tree/6b0d00ab303bf1d6dd79fdd41510ea0b91cb7b50) and [parity matrix](../../docs/requirements/FEATURE_PARITY_MATRIX.md)
- [Project requirements](https://app.notion.com/p/42715344d27a81019ec3ce251e0b3b07) and [frontend checklist](https://app.notion.com/p/42c15344d27a817282acc6b0eedefdb1)
- [Parity scope](https://app.notion.com/p/42d15344d27a81baac9bfdbb5bad83a0) and [appointment workflows](https://app.notion.com/p/42d15344d27a81fca9a9edfe44922134)

Review waiting lists and follow-ups separately. Check Jalali dates, rial labels and right-to-left layout on both 1024×768 and 1440×940 before connecting each module.
