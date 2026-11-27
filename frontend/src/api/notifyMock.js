function maskEmail(email) {
  const s = String(email || "").trim();
  const at = s.indexOf("@");
  if (at <= 0) return "";
  const local = s.slice(0, at);
  const domain = s.slice(at + 1);
  const visible = local.length <= 2 ? local[0] : local.slice(0, 2);
  return `${visible}***@${domain}`;
}

function maskPhone(phone) {
  const s = String(phone || "").trim();
  if (!s) return "";
  const digits = s.replace(/\s+/g, "");
  if (digits.length <= 4) return "****";
  return `${digits.slice(0, Math.min(4, digits.length - 2))}****${digits.slice(-2)}`;
}

function resolveActor(actor, token, ApiError) {
  if (!token) {
    throw new ApiError("Sign in required to access contacts and notifications.", {
      status: 401,
      title: "Unauthorized",
      detail: "Sign in required to access contacts and notifications.",
    });
  }
  if (actor?.role === "manager") {
    return { username: actor.username || "manager", role: "manager", category: actor.category || "" };
  }
  if (actor?.role === "supervisor") {
    return { username: actor.username || "supervisor", role: "supervisor", category: null };
  }
  throw new ApiError("Sign in as supervisor or manager to access contacts.", {
    status: 403,
    title: "Forbidden",
    detail: "Sign in as supervisor or manager to access contacts.",
  });
}

const MOCK_CONTACTS = [
  {
    contact_id: "ct_mock_1",
    name: "On-call Retail Lead",
    email_masked: "re***@satim-ops.dz",
    phone_masked: "+213****41",
    category: "retail",
    channels: ["email", "sms"],
    min_criticality: "High",
  },
  {
    contact_id: "ct_mock_2",
    name: "Telecom NOC Desk",
    email_masked: "te***@satim-ops.dz",
    phone_masked: "+213****89",
    category: "telecom",
    channels: ["email"],
    min_criticality: "Critical",
  },
  {
    contact_id: "ct_mock_3",
    name: "Operations Duty Supervisor",
    email_masked: "du***@satim-ops.dz",
    phone_masked: "+213****12",
    category: null,
    channels: ["email", "sms"],
    min_criticality: "Critical",
  },
];

let nextContactId = 10;

const MOCK_NOTIFICATIONS = [
  {
    id: 504,
    created_at: "2026-11-27T18:45:00Z",
    channel: "email",
    to_masked: "du***@satim-ops.dz",
    category: null,
    subject: "[Critical] Active payment surge on telecom channel",
    body: "Observed 2.4x expected transaction volume across 3 merchants. Recommended action: verify batch campaigns.",
    status: "simulated",
  },
  {
    id: 503,
    created_at: "2026-11-27T18:45:02Z",
    channel: "sms",
    to_masked: "+213****12",
    category: null,
    subject: "SATIM Alert #503",
    body: "Critical alert for telecom: verify batch campaigns (simulated SMS).",
    status: "simulated",
  },
  {
    id: 502,
    created_at: "2026-11-27T16:10:00Z",
    channel: "email",
    to_masked: "re***@satim-ops.dz",
    category: "retail",
    subject: "[High] Elevated decline rate in retail category",
    body: "Decline ratio rose to 18.4% in window. Review gateway connectivity.",
    status: "simulated",
  },
  {
    id: 501,
    created_at: "2026-11-27T11:20:00Z",
    channel: "sms",
    to_masked: "+213****41",
    category: "retail",
    subject: "SATIM Alert #501",
    body: "High alert for retail category: elevated decline rate (simulated SMS).",
    status: "simulated",
  },
];

export function mockGetContacts(actor, token, ApiError) {
  const resolved = resolveActor(actor, token, ApiError);
  const items = MOCK_CONTACTS.filter((c) =>
    resolved.role === "manager" ? c.category === resolved.category : true
  );
  return { items: items.map((c) => ({ ...c, channels: [...c.channels] })) };
}

export function mockCreateContact(payload, actor, token, ApiError) {
  const resolved = resolveActor(actor, token, ApiError);
  const name = String(payload?.name || "").trim();
  const rawEmail = String(payload?.email || "").trim();
  const rawPhone = String(payload?.phone || "").trim();
  const channels = Array.isArray(payload?.channels) ? payload.channels.filter(Boolean) : [];
  const minCrit = payload?.min_criticality === "Critical" ? "Critical" : "High";
  const category =
    resolved.role === "manager"
      ? resolved.category
      : payload?.category
        ? String(payload.category)
        : null;

  if (!name) {
    throw new ApiError("Contact name is required.", {
      status: 422,
      title: "Validation error",
      detail: "Contact name is required.",
    });
  }
  if (channels.length === 0) {
    throw new ApiError("Select at least one delivery channel (email or sms).", {
      status: 422,
      title: "Validation error",
      detail: "Select at least one delivery channel (email or sms).",
    });
  }
  if (channels.includes("email") && !rawEmail.includes("@")) {
    throw new ApiError("Enter a valid email address when email channel is enabled.", {
      status: 422,
      title: "Validation error",
      detail: "Enter a valid email address when email channel is enabled.",
    });
  }
  if (channels.includes("sms") && rawPhone.replace(/\D/g, "").length < 6) {
    throw new ApiError("Enter a valid phone number when SMS channel is enabled.", {
      status: 422,
      title: "Validation error",
      detail: "Enter a valid phone number when SMS channel is enabled.",
    });
  }
  if (resolved.role === "manager" && payload?.category && payload.category !== resolved.category) {
    throw new ApiError(`Managers can only create contacts for ${resolved.category}.`, {
      status: 403,
      title: "Forbidden",
      detail: `Managers can only create contacts for ${resolved.category}.`,
    });
  }

  const created = {
    contact_id: `ct_mock_${nextContactId++}`,
    name,
    email_masked: maskEmail(rawEmail) || "—",
    phone_masked: maskPhone(rawPhone) || "—",
    category,
    channels,
    min_criticality: minCrit,
  };
  MOCK_CONTACTS.unshift(created);
  return { ...created, channels: [...created.channels] };
}

export function mockDeleteContact(contactId, actor, token, ApiError) {
  const resolved = resolveActor(actor, token, ApiError);
  const idx = MOCK_CONTACTS.findIndex((c) => c.contact_id === contactId);
  if (idx === -1) {
    throw new ApiError("Contact not found.", {
      status: 404,
      title: "Not Found",
      detail: "Contact not found.",
    });
  }
  const existing = MOCK_CONTACTS[idx];
  if (resolved.role === "manager" && existing.category !== resolved.category) {
    throw new ApiError("Managers can only delete contacts in their own category.", {
      status: 403,
      title: "Forbidden",
      detail: "Managers can only delete contacts in their own category.",
    });
  }
  MOCK_CONTACTS.splice(idx, 1);
}

export function mockGetNotifications({ page = 1 } = {}, actor, token, ApiError) {
  const resolved = resolveActor(actor, token, ApiError);
  const pageSize = 15;
  const safePage = Math.max(1, Number(page) || 1);
  const filtered = MOCK_NOTIFICATIONS.filter((item) =>
    resolved.role === "manager" ? item.category === resolved.category : true
  );
  const start = (safePage - 1) * pageSize;
  return {
    mode: "dry_run",
    items: filtered.slice(start, start + pageSize),
    total: filtered.length,
    page: safePage,
    page_size: pageSize,
  };
}
