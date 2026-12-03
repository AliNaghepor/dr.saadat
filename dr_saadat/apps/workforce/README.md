# Workforce

The workforce bounded context owns doctor profiles and active status. Patients store UUID references only and call workforce application contracts for validation and display data; they do not import workforce ORM models. Primary-doctor assignment history is owned by the patients context and is distinct from historical treating-doctor records.
