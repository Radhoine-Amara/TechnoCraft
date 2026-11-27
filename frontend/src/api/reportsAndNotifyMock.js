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

function parseActor(token, ApiError) {
  if (!token) {
    throw new ApiError("Sign in required to access contacts and notifications.", {
      status: 401,
      title: "Unauthorized",
      detail: "Sign in required to access contacts and notifications.",
    });
  }
  if (token.startsWith("mock.manager.")) {
    const parts = token.split(".");
    const category = parts.slice(2, -1).join(".") || "";
    return { username: `manager.${category}`, role: "manager", category };
  }
  return { username: "supervisor", role: "supervisor", category: null };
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

export function mockGetReportSummary({
  scope = "network",
  value = "",
  from = "2026-10-01",
  to = "2026-10-31",
  detail = "summary",
} = {}) {
  const scopeTitle =
    scope === "network"
      ? "Whole network"
      : scope === "category"
        ? `Category: ${value || "all"}`
        : `Merchant: ${value || "all"}`;

  const incidents = [
    {
      incident_id: "inc_rep_1",
      rank: 1,
      title: `${scopeTitle} · Sustained transaction drop`,
      status: "Active",
      criticality: "Medium",
      original_criticality: "High",
      explained_by: [{ event_id: "evt_mock_1", name: "Back-to-School Telecom Promo" }],
      start_day: from || "2026-10-18",
      end_day: to || "2026-10-20",
      owner_team: "Operations Desk",
      first_action: "Confirm scheduled campaign window and inspect POS gateway logs.",
    },
    {
      incident_id: "inc_rep_2",
      rank: 2,
      title: `${scopeTitle} · Elevated decline rate window`,
      status: "Recovered",
      criticality: "High",
      explained_by: [],
      start_day: from || "2026-10-12",
      end_day: to || "2026-10-13",
      owner_team: "Channel Support",
      first_action: "Verify terminal settlement acknowledgements.",
    },
  ];

  const anomalies =
    detail === "detailed"
      ? [
          {
            anomaly_id: "anom_rep_101",
            day: to || "2026-10-20",
            merchant_id: scope === "merchant" && value ? value : "M_RETAIL_04",
            category: scope === "category" && value ? value : "retail",
            signal_type: "S1_sustained_drop",
            signal_label: "Sustained transaction drop",
            criticality: "Medium",
            original_criticality: "High",
            explained_by: [{ event_id: "hol_mock_3", name: "Mawlid Observation Window" }],
            explanation:
              "Observed daily transaction count fell below expected band while overlapping a calendar observation window.",
            recommended_action: "Keep monitoring recovery at next settlement cutover.",
          },
          {
            anomaly_id: "anom_rep_102",
            day: from || "2026-10-12",
            merchant_id: scope === "merchant" && value ? value : "M_TELECOM_02",
            category: scope === "category" && value ? value : "telecom",
            signal_type: "S3_decline_spike",
            signal_label: "Elevated decline rate",
            criticality: "High",
            explained_by: [],
            explanation: "Declined payments share rose above baseline during peak evening window.",
            recommended_action: "Check issuer gateway response codes for that evening.",
          },
        ]
      : [];

  return {
    scope,
    value: scope === "network" ? null : value || null,
    window: { start: from || "2026-10-01", end: to || "2026-10-31" },
    generated_at: new Date().toISOString(),
    kpis: {
      tx_count: scope === "merchant" ? 4280 : scope === "category" ? 28450 : 142300,
      amount_sum: scope === "merchant" ? 18500000 : scope === "category" ? 94200000 : 485000000,
      approval_rate: 0.914,
      reject_rate: 0.062,
      cancel_rate: 0.024,
    },
    sections: [
      {
        id: "overview",
        title: "Window Overview",
        items: [
          `Scope evaluated: ${scopeTitle} across ${from || "2026-10-01"} to ${to || "2026-10-31"}.`,
          "Overall payment approval stayed above 91% with localized decline variance during peak hours.",
        ],
      },
      {
        id: "incidents",
        title: "Incident Summary",
        items: [
          `${incidents.length} prioritized incidents recorded in window (1 attributed to a scheduled calendar event).`,
        ],
      },
      {
        id: "outlook",
        title: "Operational Next Steps",
        items: [
          "Continue tracking open incidents until automated recovery confirmation.",
          "Ensure upcoming calendar events are entered before day-close evaluation.",
        ],
      },
    ],
    incidents,
    anomalies,
  };
}

export function mockDownloadReportCsv(params = {}) {
  const report = mockGetReportSummary(params);
  const lines = [
    "type,id,title_or_signal,day_or_window,criticality,original_criticality,explained_by",
  ];
  for (const inc of report.incidents) {
    const exp = (inc.explained_by || []).map((e) => e.name).join(" | ");
    lines.push(
      [
        "incident",
        inc.incident_id,
        `"${String(inc.title || "").replace(/"/g, '""')}"`,
        `${inc.start_day}..${inc.end_day}`,
        inc.criticality || "",
        inc.original_criticality || "",
        `"${exp.replace(/"/g, '""')}"`,
      ].join(",")
    );
  }
  for (const anom of report.anomalies || []) {
    const exp = (anom.explained_by || []).map((e) => e.name).join(" | ");
    lines.push(
      [
        "anomaly",
        anom.anomaly_id,
        `"${String(anom.signal_label || "").replace(/"/g, '""')}"`,
        anom.day || "",
        anom.criticality || "",
        anom.original_criticality || "",
        `"${exp.replace(/"/g, '""')}"`,
      ].join(",")
    );
  }
  const blob = new Blob([lines.join("\n")], { type: "text/csv;charset=utf-8" });
  const suffix = report.value ? `${report.scope}-${report.value}` : report.scope;
  const filename = `satim-summary-${suffix}.csv`;
  const url = URL.createObjectURL(blob);
  const a = Object.assign(document.createElement("a"), { href: url, download: filename });
  document.body.appendChild(a);
  a.click();
  a.remove();
  URL.revokeObjectURL(url);
  return { filename };
}

export function mockGetContacts(token, ApiError) {
  const actor = parseActor(token, ApiError);
  const items = MOCK_CONTACTS.filter((c) =>
    actor.role === "manager" ? c.category === actor.category : true
  );
  return { items: items.map((c) => ({ ...c, channels: [...c.channels] })) };
}

export function mockCreateContact(payload, token, ApiError) {
  const actor = parseActor(token, ApiError);
  const name = String(payload?.name || "").trim();
  const rawEmail = String(payload?.email || "").trim();
  const rawPhone = String(payload?.phone || "").trim();
  const channels = Array.isArray(payload?.channels) ? payload.channels.filter(Boolean) : [];
  const minCrit = payload?.min_criticality === "Critical" ? "Critical" : "High";
  const category =
    actor.role === "manager" ? actor.category : payload?.category ? String(payload.category) : null;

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
  if (actor.role === "manager" && payload?.category && payload.category !== actor.category) {
    throw new ApiError(`Managers can only create contacts for ${actor.category}.`, {
      status: 403,
      title: "Forbidden",
      detail: `Managers can only create contacts for ${actor.category}.`,
    });
  }

  // Mask immediately; raw email and phone are never retained in state.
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

export function mockDeleteContact(contactId, token, ApiError) {
  const actor = parseActor(token, ApiError);
  const idx = MOCK_CONTACTS.findIndex((c) => c.contact_id === contactId);
  if (idx === -1) {
    throw new ApiError("Contact not found.", {
      status: 404,
      title: "Not Found",
      detail: "Contact not found.",
    });
  }
  const existing = MOCK_CONTACTS[idx];
  if (actor.role === "manager" && existing.category !== actor.category) {
    throw new ApiError("Managers can only delete contacts in their own category.", {
      status: 403,
      title: "Forbidden",
      detail: "Managers can only delete contacts in their own category.",
    });
  }
  MOCK_CONTACTS.splice(idx, 1);
}

export function mockGetNotifications({ page = 1 } = {}, token, ApiError) {
  const actor = parseActor(token, ApiError);
  const pageSize = 15;
  const safePage = Math.max(1, Number(page) || 1);
  const filtered = MOCK_NOTIFICATIONS.filter((item) =>
    actor.role === "manager" ? item.category === actor.category : true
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
