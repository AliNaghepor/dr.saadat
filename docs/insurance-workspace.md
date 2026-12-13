# Connected insurance workspace

The desktop renderer uses the same Django API as the other operational modules.
It does not access PostgreSQL directly.

- The submission queue is scoped to one insurer. It lists completed treatments
  with a positive insurance share on already-sent referrals and excludes items
  already in a claim. “Select all pages” validates the whole selection and does
  not truncate: a batch over 100 referrals must be divided explicitly. Confirming
  a batch records it locally. It does not transmit documents to an insurer.
  The three receipt indicators use patient-record physical receipt flags.
  Generic uploaded photo/radiograph categories are not presented as a verified
  before-treatment photo, after-treatment photo, or CBCT.
- The history's colored cards are server-backed review filters. Counts respect
  the insurer, date, and search filters without counting only the visible page.
  An individual print action is scoped to the claim batch plus referral, not just
  the patient or insurer. Dates of sending and physical delivery are independent.
- The optional company commitment cap is stored and audited as metadata. It does
  not override insurance referral limits or adjudication.
- Tariff activation changes only the selected insurer version. The database permits
  only one active version per insurer; to switch versions, explicitly deactivate
  the current one before activating another. Historical tariff items are retained.
- The deductions table shows actual decisions and amounts for the displayed history
  page. Review/receipt permissions and constraints remain on the server.

## Built-in insurer forms

The app generates the Tejarat No landscape and Bank Keshavarzi portrait forms
from native tables, text, and their logos. No PDF, full-page image, or separate
Host configuration is required. Other insurers use the default form. Authorized
single-referral print requests return only the patient details needed for that
referral. Missing values are left blank and can be entered for the current print
without changing the original record.
