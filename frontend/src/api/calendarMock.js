const MOCK_ITEMS = [
  {
    event_id: "fixed_2026_01_01",
    name: "New Year's Day",
    kind: "fixed_holiday",
    start_day: "2026-01-01",
    end_day: "2026-01-01",
    scope: "network",
    scope_value: null,
    expected_effect: "lower",
    created_by: "system",
    created_at: "2026-01-01T00:00:00Z",
    editable: false,
  },
  {
    event_id: "fixed_2026_05_01",
    name: "Labour Day",
    kind: "fixed_holiday",
    start_day: "2026-05-01",
    end_day: "2026-05-01",
    scope: "network",
    scope_value: null,
    expected_effect: "lower",
    created_by: "system",
    created_at: "2026-01-01T00:00:00Z",
    editable: false,
  },
  {
    event_id: "fixed_2026_07_05",
    name: "Independence Day",
    kind: "fixed_holiday",
    start_day: "2026-07-05",
    end_day: "2026-07-05",
    scope: "network",
    scope_value: null,
    expected_effect: "lower",
    created_by: "system",
    created_at: "2026-01-01T00:00:00Z",
    editable: false,
  },
  {
    event_id: "fixed_2026_11_01",
    name: "Revolution Day",
    kind: "fixed_holiday",
    start_day: "2026-11-01",
    end_day: "2026-11-01",
    scope: "network",
    scope_value: null,
    expected_effect: "lower",
    created_by: "system",
    created_at: "2026-01-01T00:00:00Z",
    editable: false,
  },
  {
    event_id: "evt_mock_1",
    name: "Back-to-School Telecom Promo",
    kind: "event",
    start_day: "2026-11-10",
    end_day: "2026-11-12",
    scope: "category",
    scope_value: "telecom",
    expected_effect: "higher",
    created_by: "manager.telecom",
    created_at: "2026-11-01T09:00:00Z",
    editable: true,
  },
  {
    event_id: "evt_mock_2",
    name: "Autumn Retail Campaign",
    kind: "event",
    start_day: "2026-11-20",
    end_day: "2026-11-22",
    scope: "category",
    scope_value: "retail",
    expected_effect: "higher",
    created_by: "supervisor",
    created_at: "2026-11-05T10:30:00Z",
    editable: true,
  },
  {
    event_id: "hol_mock_3",
    name: "Mawlid Observation Window",
    kind: "holiday",
    start_day: "2026-11-26",
    end_day: "2026-11-27",
    scope: "network",
    scope_value: null,
    expected_effect: "lower",
    created_by: "supervisor",
    created_at: "2026-11-02T08:00:00Z",
    editable: true,
  },
];

let nextMockId = 100;

function parseActorFromToken(token, ApiError) {
  if (!token) {
    throw new ApiError("Sign in required to modify the calendar.", {
      status: 401,
      title: "Unauthorized",
      detail: "Sign in required to modify the calendar.",
    });
  }
  if (token.startsWith("mock.supervisor.")) {
    return { username: "supervisor", role: "supervisor", category: null };
  }
  if (token.startsWith("mock.manager.")) {
    const parts = token.split(".");
    const category = parts.slice(2, -1).join(".") || "";
    return { username: `manager.${category}`, role: "manager", category };
  }
  return { username: "supervisor", role: "supervisor", category: null };
}

function validateCalendarPayload(payload, actor, ApiError) {
  const name = String(payload?.name || "").trim();
  const kind = payload?.kind || "event";
  const startDay = String(payload?.start_day || "").trim();
  const endDay = String(payload?.end_day || startDay).trim();
  const scope = payload?.scope || "category";
  const scopeValue = scope === "network" ? null : String(payload?.scope_value || "").trim() || null;
  const expectedEffect = payload?.expected_effect || "none";

  if (!name) {
    throw new ApiError("Event name is required.", {
      status: 422,
      title: "Validation error",
      detail: "Event name is required.",
    });
  }
  if (!/^\d{4}-\d{2}-\d{2}$/.test(startDay) || !/^\d{4}-\d{2}-\d{2}$/.test(endDay)) {
    throw new ApiError("Start and end day must be YYYY-MM-DD.", {
      status: 422,
      title: "Validation error",
      detail: "Start and end day must be YYYY-MM-DD.",
    });
  }
  if (startDay > endDay) {
    throw new ApiError("End day cannot be earlier than start day.", {
      status: 422,
      title: "Validation error",
      detail: "End day cannot be earlier than start day.",
    });
  }
  if (kind !== "holiday" && kind !== "event") {
    throw new ApiError("Invalid event kind.", {
      status: 422,
      title: "Validation error",
      detail: "Kind must be holiday or event.",
    });
  }
  if (scope !== "network" && !scopeValue) {
    throw new ApiError("Select a category or merchant for non-network scope.", {
      status: 422,
      title: "Validation error",
      detail: "Select a category or merchant for non-network scope.",
    });
  }

  if (actor.role === "manager") {
    if (kind !== "event") {
      throw new ApiError("Only supervisor can create or edit holidays.", {
        status: 403,
        title: "Forbidden",
        detail: "Only supervisor can create or edit holidays.",
      });
    }
    if (scope === "network") {
      throw new ApiError("Managers cannot create network-wide events.", {
        status: 403,
        title: "Forbidden",
        detail: "Managers cannot create network-wide events.",
      });
    }
    if (scope === "category" && scopeValue !== actor.category) {
      throw new ApiError(`Managers can only edit events in ${actor.category}.`, {
        status: 403,
        title: "Forbidden",
        detail: `Managers can only edit events in ${actor.category}.`,
      });
    }
  }

  return {
    name,
    kind,
    start_day: startDay,
    end_day: endDay,
    scope,
    scope_value: scopeValue,
    expected_effect: expectedEffect,
  };
}

export function mockGetCalendar({ from, to } = {}) {
  const items = MOCK_ITEMS.filter((item) => {
    if (from && item.end_day < from) return false;
    if (to && item.start_day > to) return false;
    return true;
  }).sort((a, b) => a.start_day.localeCompare(b.start_day));
  return { items: items.map((x) => ({ ...x })) };
}

export function mockCreateCalendarEvent(payload, token, ApiError) {
  const actor = parseActorFromToken(token, ApiError);
  const clean = validateCalendarPayload(payload, actor, ApiError);
  const created = {
    event_id: `cal_mock_${nextMockId++}`,
    ...clean,
    created_by: actor.username,
    created_at: new Date().toISOString(),
    editable: true,
  };
  MOCK_ITEMS.push(created);
  return { ...created };
}

export function mockUpdateCalendarEvent(eventId, payload, token, ApiError) {
  const actor = parseActorFromToken(token, ApiError);
  const idx = MOCK_ITEMS.findIndex((item) => item.event_id === eventId);
  if (idx === -1) {
    throw new ApiError("Calendar event not found.", {
      status: 404,
      title: "Not Found",
      detail: "Calendar event not found.",
    });
  }
  const existing = MOCK_ITEMS[idx];
  if (existing.kind === "fixed_holiday" || existing.editable === false) {
    throw new ApiError("Fixed holidays cannot be modified.", {
      status: 403,
      title: "Forbidden",
      detail: "Fixed holidays cannot be modified.",
    });
  }
  if (
    actor.role === "manager" &&
    (existing.kind !== "event" ||
      existing.scope === "network" ||
      (existing.scope === "category" && existing.scope_value !== actor.category))
  ) {
    throw new ApiError("Managers can only modify events in their own category.", {
      status: 403,
      title: "Forbidden",
      detail: "Managers can only modify events in their own category.",
    });
  }
  const clean = validateCalendarPayload(payload, actor, ApiError);
  const updated = { ...existing, ...clean };
  MOCK_ITEMS[idx] = updated;
  return { ...updated };
}

export function mockDeleteCalendarEvent(eventId, token, ApiError) {
  const actor = parseActorFromToken(token, ApiError);
  const idx = MOCK_ITEMS.findIndex((item) => item.event_id === eventId);
  if (idx === -1) {
    throw new ApiError("Calendar event not found.", {
      status: 404,
      title: "Not Found",
      detail: "Calendar event not found.",
    });
  }
  const existing = MOCK_ITEMS[idx];
  if (existing.kind === "fixed_holiday" || existing.editable === false) {
    throw new ApiError("Fixed holidays cannot be deleted.", {
      status: 403,
      title: "Forbidden",
      detail: "Fixed holidays cannot be deleted.",
    });
  }
  if (
    actor.role === "manager" &&
    (existing.kind !== "event" ||
      existing.scope === "network" ||
      (existing.scope === "category" && existing.scope_value !== actor.category))
  ) {
    throw new ApiError("Managers can only delete events in their own category.", {
      status: 403,
      title: "Forbidden",
      detail: "Managers can only delete events in their own category.",
    });
  }
  MOCK_ITEMS.splice(idx, 1);
}
