"""Prevent deletion of the database's installation identity."""

from django.db import migrations  # noqa: I001


FORWARD_SQL = """
CREATE FUNCTION clinic_prevent_installation_delete()
RETURNS trigger
LANGUAGE plpgsql
AS $$
BEGIN
    RAISE EXCEPTION 'Installation records cannot be deleted.'
        USING ERRCODE = 'integrity_constraint_violation';
END;
$$;

CREATE TRIGGER clinic_installation_no_delete
BEFORE DELETE ON clinic_installation
FOR EACH ROW
EXECUTE FUNCTION clinic_prevent_installation_delete();
"""

REVERSE_SQL = """
DROP TRIGGER IF EXISTS clinic_installation_no_delete ON clinic_installation;
DROP FUNCTION IF EXISTS clinic_prevent_installation_delete();
"""


class Migration(migrations.Migration):
    dependencies = [("clinic", "0001_initial")]

    operations = [migrations.RunSQL(FORWARD_SQL, REVERSE_SQL)]
