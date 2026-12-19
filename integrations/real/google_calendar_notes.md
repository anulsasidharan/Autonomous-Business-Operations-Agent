# Real calendar adapter (Google Calendar / Microsoft Graph) - what to implement

Contract: `integrations/protocols.py::CalendarService` (`available_slots`, `create_meeting`).

Google Calendar:
* `available_slots` -> `freebusy.query` for the sales calendar, then subtract busy ranges from business hours
  (reuse the slot arithmetic in `integrations/mock/services.py::MockCalendarService`).
* `create_meeting` -> `events.insert` with `conferenceDataVersion=1` for a Meet link. Return
  `{external_id: event.id, provider: "google", status: "confirmed"}`.
* Auth: OAuth service account with domain-wide delegation, or per-user OAuth stored in Supabase.

Microsoft Graph: `/me/calendar/getSchedule` and `/me/events` are the equivalents.

`create_meeting` must remain behind the approval gate (`approval_required_create_meeting`).
Set `CALENDAR_MODE=google` and register the class in `integrations/factory.py::get_calendar`.
